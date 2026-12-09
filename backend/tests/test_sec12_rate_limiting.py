"""SEC-12 / TC-35: API request rate limiting, RFC 9457 429 responses and abuse telemetry."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.core.config import Settings
from app.core.rate_limit import (
    TokenBucketRateLimiter,
    caller_identity,
    classify_scope,
    resolve_client_ip,
)
from app.core.telemetry import telemetry_registry
from app.main import create_app
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.engine import Engine
from starlette.requests import Request


class _FakeClock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


def _settings(tmp_path: Path, **overrides: object) -> Settings:
    base: dict[str, object] = {
        "app_env": "test",
        "oidc_mode": "mock",
        "model_gateway_mode": "mock",
        "allow_synthetic_seed": False,
        "quarantine_storage_dir": str(tmp_path),
        "rate_limit_default_per_minute": 10,
        "rate_limit_strict_per_minute": 2,
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def _request(headers: dict[str, str], client_host: str = "203.0.113.10") -> Request:
    raw = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers.items()]
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/v1/me",
        "headers": raw,
        "client": (client_host, 50000),
    }
    return Request(scope)


# --- Token bucket algorithm -------------------------------------------------------------


def test_token_bucket_allows_burst_then_denies_with_retry_hint() -> None:
    clock = _FakeClock()
    limiter = TokenBucketRateLimiter(max_tracked_keys=100, clock=clock)

    decisions = [limiter.check("k", limit_per_minute=3) for _ in range(4)]

    assert [d.allowed for d in decisions] == [True, True, True, False]
    assert decisions[2].remaining == 0
    # 3/min refill = one token every 20 seconds.
    assert decisions[3].retry_after_seconds == 20
    assert decisions[3].limit == 3


def test_token_bucket_refills_over_time_and_never_exceeds_capacity() -> None:
    clock = _FakeClock()
    limiter = TokenBucketRateLimiter(max_tracked_keys=100, clock=clock)
    for _ in range(3):
        limiter.check("k", limit_per_minute=3)
    assert limiter.check("k", limit_per_minute=3).allowed is False

    clock.now += 20.0
    assert limiter.check("k", limit_per_minute=3).allowed is True
    assert limiter.check("k", limit_per_minute=3).allowed is False

    # A long idle period refills only up to the configured capacity.
    clock.now += 3_600.0
    allowed = [limiter.check("k", limit_per_minute=3).allowed for _ in range(4)]
    assert allowed == [True, True, True, False]


def test_token_bucket_keys_are_independent_and_memory_bounded() -> None:
    limiter = TokenBucketRateLimiter(max_tracked_keys=2, clock=_FakeClock())
    assert limiter.check("a", limit_per_minute=1).allowed is True
    assert limiter.check("a", limit_per_minute=1).allowed is False
    assert limiter.check("b", limit_per_minute=1).allowed is True

    limiter.check("c", limit_per_minute=1)
    assert limiter.tracked_keys == 2  # least recently used key evicted


def test_token_bucket_rejects_invalid_configuration() -> None:
    with pytest.raises(ValueError):
        TokenBucketRateLimiter(max_tracked_keys=0)
    with pytest.raises(ValueError):
        TokenBucketRateLimiter(max_tracked_keys=1).check("k", limit_per_minute=0)


# --- Scope classification and caller identity -------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "expected"),
    [
        ("GET", "/healthz", None),
        ("GET", "/health/ready", None),
        ("GET", "/metrics/prometheus", None),
        ("OPTIONS", "/api/v1/quotes", None),
        ("POST", "/api/v1/auth/mock-token", "strict"),
        ("POST", "/api/v1/exports", "strict"),
        ("POST", "/api/v1/deletion-requests/abc/execute", "strict"),
        ("POST", "/api/v1/privacy/restore-reconcile", "strict"),
        ("GET", "/api/v1/exports", "default"),
        ("POST", "/api/v1/quotes", "default"),
        ("POST", "/api/v1/webhooks/email/mock", "default"),
    ],
)
def test_classify_scope(method: str, path: str, expected: str | None) -> None:
    assert classify_scope(method, path) == expected


def test_forwarded_for_is_ignored_without_trusted_proxies() -> None:
    ip = resolve_client_ip(
        peer_host="10.0.0.5", forwarded_for="198.51.100.7", trusted_proxy_hops=0
    )
    assert ip == "10.0.0.5"


def test_forwarded_for_uses_rightmost_trusted_hop_and_rejects_garbage() -> None:
    spoofed_chain = "1.2.3.4, 198.51.100.7"
    assert (
        resolve_client_ip(peer_host="10.0.0.5", forwarded_for=spoofed_chain, trusted_proxy_hops=1)
        == "198.51.100.7"
    )
    assert (
        resolve_client_ip(peer_host="10.0.0.5", forwarded_for=spoofed_chain, trusted_proxy_hops=2)
        == "1.2.3.4"
    )
    assert (
        resolve_client_ip(peer_host="10.0.0.5", forwarded_for="not-an-ip", trusted_proxy_hops=1)
        == "10.0.0.5"
    )
    assert (
        resolve_client_ip(peer_host="10.0.0.5", forwarded_for="198.51.100.7", trusted_proxy_hops=3)
        == "10.0.0.5"
    )


def test_caller_identity_hashes_bearer_tokens_and_falls_back_to_ip() -> None:
    token_identity = caller_identity(
        _request({"Authorization": "Bearer synthetic-secret-token"}), trusted_proxy_hops=0
    )
    assert token_identity.startswith("tok:")
    assert "synthetic-secret-token" not in token_identity
    assert len(token_identity) == len("tok:") + 32

    anon_identity = caller_identity(_request({}), trusted_proxy_hops=0)
    assert anon_identity == "ip:203.0.113.10"


# --- End-to-end through the FastAPI middleware stack -------------------------------------


def test_default_scope_returns_rfc9457_429_with_retry_after_and_headers(
    sqlite_engine: Engine, tmp_path: Path
) -> None:
    telemetry_registry.reset()
    app = create_app(settings=_settings(tmp_path), engine=sqlite_engine)
    origin = {"Origin": "http://localhost:3000"}

    with TestClient(app) as client:
        for _ in range(10):
            assert client.get("/api/v1/system/capabilities", headers=origin).status_code == 200

        res = client.get("/api/v1/system/capabilities", headers=origin)

        assert res.status_code == 429
        assert res.headers["content-type"].startswith("application/problem+json")
        assert int(res.headers["Retry-After"]) >= 1
        body = res.json()
        assert body["code"] == "RATE_LIMITED"
        assert body["status"] == 429
        assert body["trace_id"] == res.headers["X-Request-ID"]
        # Outer middleware still applies security and CORS headers to throttled responses.
        assert res.headers["X-Content-Type-Options"] == "nosniff"
        assert res.headers["access-control-allow-origin"] == "http://localhost:3000"
        exposed = res.headers["access-control-expose-headers"].lower()
        assert "retry-after" in exposed

        # Health and monitoring stay available while the caller is throttled.
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 200
        metrics = client.get("/metrics/prometheus")
        assert metrics.status_code == 200
        assert 'freightops_http_rate_limited_total{scope="default"} 1' in metrics.text
        assert 'freightops_http_rate_limited_total{scope="strict"} 0' in metrics.text


def test_distinct_bearer_tokens_have_independent_budgets(
    sqlite_engine: Engine, tmp_path: Path
) -> None:
    app = create_app(settings=_settings(tmp_path), engine=sqlite_engine)
    with TestClient(app) as client:
        first = {"Authorization": "Bearer synthetic-token-one"}
        second = {"Authorization": "Bearer synthetic-token-two"}
        for _ in range(10):
            client.get("/api/v1/system/capabilities", headers=first)
        assert client.get("/api/v1/system/capabilities", headers=first).status_code == 429
        assert client.get("/api/v1/system/capabilities", headers=second).status_code == 200


def test_strict_scope_limits_credential_issuance_independently(
    sqlite_engine: Engine, tmp_path: Path
) -> None:
    app = create_app(settings=_settings(tmp_path), engine=sqlite_engine)
    with TestClient(app) as client:
        for _ in range(2):
            assert client.post("/api/v1/auth/mock-token", json={}).status_code != 429
        throttled = client.post("/api/v1/auth/mock-token", json={})
        assert throttled.status_code == 429
        assert throttled.json()["code"] == "RATE_LIMITED"
        # The strict bucket does not consume the caller's default-scope budget.
        assert client.get("/api/v1/system/capabilities").status_code == 200


def test_rate_limiting_can_be_disabled_for_local_and_test_only(
    sqlite_engine: Engine, tmp_path: Path
) -> None:
    app = create_app(
        settings=_settings(tmp_path, rate_limit_enabled=False), engine=sqlite_engine
    )
    with TestClient(app) as client:
        statuses = {client.get("/api/v1/system/capabilities").status_code for _ in range(15)}
    assert statuses == {200}
    assert not hasattr(app.state, "rate_limiter")


def test_staging_and_production_refuse_disabled_rate_limiting(tmp_path: Path) -> None:
    for env in ("staging", "production"):
        with pytest.raises(ValidationError, match="rate_limit_enabled"):
            Settings(
                app_env=env,  # type: ignore[arg-type]
                oidc_mode="oidc",
                model_gateway_mode="disabled",
                allow_synthetic_seed=False,
                rate_limit_enabled=False,
                quarantine_storage_dir=str(tmp_path),
            )


def test_abuse_alert_rules_reference_exported_metrics() -> None:
    alerts = (
        Path(__file__).resolve().parents[2] / "infrastructure/observability/alerts.yml"
    ).read_text(encoding="utf-8")
    assert "FreightOpsRateLimitSurge" in alerts
    assert "freightops_http_rate_limited_total" in alerts
    assert "FreightOpsUnauthorizedAttemptSpike" in alerts
    assert 'status=~"401|403"' in alerts
