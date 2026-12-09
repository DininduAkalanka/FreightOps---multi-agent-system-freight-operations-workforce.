"""SRE Prometheus exposition tests verifying alerts.yml metric alignment & cardinality bounds."""

from __future__ import annotations

import uuid
from pathlib import Path

from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.telemetry import telemetry_registry
from app.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants


def test_prometheus_endpoint_emits_all_alerts_yml_series_and_bounds_cardinality(
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
    tmp_path: Path,
) -> None:
    telemetry_registry.reset()
    cfg = Settings(
        app_env="test",
        oidc_mode="mock",
        model_gateway_mode="mock",
        allow_synthetic_seed=False,
        quarantine_storage_dir=str(tmp_path),
    )
    app = create_app(settings=cfg, engine=sqlite_engine)
    oidc = MockOIDCAdapter(cfg)
    tok = oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Coord Alpha",
        mfa_verified=True,
    )
    headers = {"Authorization": f"Bearer {tok}", "X-Tenant-ID": str(seeded_tenants.tenant_a_id)}

    with TestClient(app) as client:
        # 1. Hit healthz, quota summary, unmatched 404 probe, model gateway & quarantine block.
        assert client.get("/healthz").status_code == 200
        assert client.get(f"/api/v1/nonexistent/{uuid.uuid4()}").status_code == 404
        assert client.get("/api/v1/usage", headers=headers).status_code == 200

        # Simulate DLQ transition + model gateway + quarantine counters via domain instrumentation.
        telemetry_registry.observe_model_gateway(provider="mock", duration_seconds=0.042)
        telemetry_registry.record_quarantine_blocked(reason="EICAR_TEST_SIGNATURE")
        telemetry_registry.adjust_jobs_dlq(1)

        prom_res = client.get("/metrics/prometheus")
        assert prom_res.status_code == 200
        assert "text/plain" in prom_res.headers["content-type"]
        body = prom_res.text

    # Every metric family used by infrastructure/observability/alerts.yml must exist verbatim.
    required_series = (
        "freightops_http_requests_total",
        "freightops_http_request_duration_seconds_bucket",
        "freightops_model_gateway_duration_seconds_bucket",
        "freightops_tenant_ai_usage_month",
        "freightops_tenant_ai_quota_limit",
        "freightops_ai_kill_switch_enabled 0",
        "freightops_quarantine_blocked_total",
        "freightops_jobs_dlq_total 1",
        "freightops_db_pool_checked_out",
        "freightops_db_pool_size",
    )
    for series in required_series:
        assert series in body, f"Missing expected Prometheus series '{series}' in:\n{body}"

    # 404 URLs must collapse to route="unmatched" to prevent label cardinality explosions.
    assert 'route="unmatched"' in body
    assert "/api/v1/nonexistent/" not in body

    # Raw tenant UUIDs must NEVER leak into Prometheus scrape output.
    assert str(seeded_tenants.tenant_a_id) not in body

    # Cross-check against actual alerts.yml rules text to guarantee ongoing contract parity.
    alerts_path = Path(__file__).resolve().parents[2] / "infrastructure/observability/alerts.yml"
    alerts_text = alerts_path.read_text(encoding="utf-8")
    for metric_name in (
        "freightops_http_requests_total",
        "freightops_http_request_duration_seconds_bucket",
        "freightops_model_gateway_duration_seconds_bucket",
        "freightops_tenant_ai_usage_month",
        "freightops_tenant_ai_quota_limit",
        "freightops_ai_kill_switch_enabled",
        "freightops_quarantine_blocked_total",
        "freightops_jobs_dlq_total",
        "freightops_db_pool_checked_out",
        "freightops_db_pool_size",
        "freightops_http_rate_limited_total",
    ):
        assert metric_name in alerts_text
        assert metric_name in body


def test_prometheus_reflects_kill_switch_and_dlq_replay_decrement(
    sqlite_engine: Engine,
    tmp_path: Path,
) -> None:
    telemetry_registry.reset()
    cfg = Settings(
        app_env="test",
        oidc_mode="mock",
        model_gateway_mode="mock",
        ai_kill_switch_enabled=True,
        allow_synthetic_seed=False,
        quarantine_storage_dir=str(tmp_path),
    )
    app = create_app(settings=cfg, engine=sqlite_engine)
    telemetry_registry.adjust_jobs_dlq(2)
    telemetry_registry.adjust_jobs_dlq(-1)

    with TestClient(app) as client:
        res = client.get("/metrics/prometheus")
        assert res.status_code == 200
        assert "freightops_ai_kill_switch_enabled 1" in res.text
        assert "freightops_jobs_dlq_total 1" in res.text
