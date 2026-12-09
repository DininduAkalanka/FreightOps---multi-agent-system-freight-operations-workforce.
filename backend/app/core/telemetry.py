"""Thread-safe, dependency-free Prometheus/OpenMetrics 0.0.4 registry matching alerts.yml."""

from __future__ import annotations

import threading
from collections import defaultdict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

    from app.core.config import Settings

_HTTP_BUCKETS: tuple[float, ...] = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
)
_MODEL_GATEWAY_BUCKETS: tuple[float, ...] = (0.05, 0.25, 1.0, 2.5, 5.0, 15.0, 30.0, 60.0)
_RATE_LIMIT_SCOPES: tuple[str, ...] = ("default", "strict")


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _format_labels(pairs: dict[str, str]) -> str:
    if not pairs:
        return ""
    inner = ",".join(f'{k}="{_escape_label(v)}"' for k, v in pairs.items())
    return f"{{{inner}}}"


def _format_float(value: float) -> str:
    if value == float("inf"):
        return "+Inf"
    return f"{value:.6f}".rstrip("0").rstrip(".") or "0"


class TelemetryRegistry:
    """In-process Prometheus exposition state for FreightOps API & worker paths."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._http_requests: dict[tuple[str, str, str], int] = defaultdict(int)
        self._http_hist_buckets: dict[str, list[int]] = {}
        self._http_hist_sum: dict[str, float] = defaultdict(float)
        self._http_hist_count: dict[str, int] = defaultdict(int)

        self._gw_hist_buckets: dict[str, list[int]] = {}
        self._gw_hist_sum: dict[str, float] = defaultdict(float)
        self._gw_hist_count: dict[str, int] = defaultdict(int)

        self._quarantine_blocked: dict[str, int] = defaultdict(int)
        self._rate_limited: dict[str, int] = defaultdict(int)
        self._jobs_dlq_total: int = 0
        self._tenant_quota: dict[str, tuple[int, int]] = {}

    def reset(self) -> None:
        """Reset counters and gauges (intended solely for deterministic unit tests)."""
        with self._lock:
            self._http_requests.clear()
            self._http_hist_buckets.clear()
            self._http_hist_sum.clear()
            self._http_hist_count.clear()
            self._gw_hist_buckets.clear()
            self._gw_hist_sum.clear()
            self._gw_hist_count.clear()
            self._quarantine_blocked.clear()
            self._rate_limited.clear()
            self._jobs_dlq_total = 0
            self._tenant_quota.clear()

    def record_http_request(
        self,
        *,
        method: str,
        route: str,
        status_code: int,
        duration_seconds: float,
    ) -> None:
        """Record bounded-cardinality HTTP request count and duration histogram."""
        bounded_method = method.upper()[:16]
        bounded_route = route[:120]
        bounded_status = str(status_code)
        dur = max(0.0, float(duration_seconds))

        with self._lock:
            self._http_requests[(bounded_method, bounded_route, bounded_status)] += 1
            counts = self._http_hist_buckets.get(bounded_route)
            if counts is None:
                counts = [0] * len(_HTTP_BUCKETS)
                self._http_hist_buckets[bounded_route] = counts
            for idx, bound in enumerate(_HTTP_BUCKETS):
                if dur <= bound:
                    counts[idx] += 1
            self._http_hist_sum[bounded_route] += dur
            self._http_hist_count[bounded_route] += 1

    def observe_model_gateway(self, *, provider: str, duration_seconds: float) -> None:
        """Record model gateway call latency matching FreightOpsAiGatewayLatencyBreach."""
        bounded_provider = (provider or "unknown").strip()[:32]
        dur = max(0.0, float(duration_seconds))
        with self._lock:
            counts = self._gw_hist_buckets.get(bounded_provider)
            if counts is None:
                counts = [0] * len(_MODEL_GATEWAY_BUCKETS)
                self._gw_hist_buckets[bounded_provider] = counts
            for idx, bound in enumerate(_MODEL_GATEWAY_BUCKETS):
                if dur <= bound:
                    counts[idx] += 1
            self._gw_hist_sum[bounded_provider] += dur
            self._gw_hist_count[bounded_provider] += 1

    def record_quarantine_blocked(self, *, reason: str) -> None:
        """Increment blocked-file counter matching FreightOpsQuarantineMalwareSpike."""
        bounded_reason = (reason or "QUARANTINE_BLOCKED").strip()[:64]
        with self._lock:
            self._quarantine_blocked[bounded_reason] += 1

    def record_rate_limited(self, *, scope: str) -> None:
        """Increment SEC-12 rejected-request counter (bounded to known scopes)."""
        bounded_scope = scope if scope in _RATE_LIMIT_SCOPES else "default"
        with self._lock:
            self._rate_limited[bounded_scope] += 1

    def adjust_jobs_dlq(self, delta: int) -> None:
        """Adjust in-process dead-lettered job gauge cleanly on failure/replay."""
        with self._lock:
            self._jobs_dlq_total = max(0, self._jobs_dlq_total + int(delta))

    def set_tenant_ai_quota(self, *, tenant_pseudonym: str, used: int, limit: int) -> None:
        """Publish anonymized per-tenant AI quota metrics (never exposes raw tenant UUID)."""
        clean_pseudo = (tenant_pseudonym or "unknown")[:16]
        with self._lock:
            self._tenant_quota[clean_pseudo] = (max(0, int(used)), max(0, int(limit)))

    def render_prometheus(self, *, settings: Settings, engine: Engine | None = None) -> str:
        """Render Prometheus 0.0.4 text exposition covering all alerts.yml metric families."""
        lines: list[str] = []

        with self._lock:
            http_req = dict(self._http_requests)
            http_buckets = {k: list(v) for k, v in self._http_hist_buckets.items()}
            http_sum = dict(self._http_hist_sum)
            http_count = dict(self._http_hist_count)

            gw_buckets = {k: list(v) for k, v in self._gw_hist_buckets.items()}
            gw_sum = dict(self._gw_hist_sum)
            gw_count = dict(self._gw_hist_count)

            quarantine_blocked = dict(self._quarantine_blocked)
            rate_limited = dict(self._rate_limited)
            dlq_total = self._jobs_dlq_total
            tenant_quota = dict(self._tenant_quota)

        lines.extend(
            [
                "# HELP freightops_http_requests_total HTTP requests by route template and status.",
                "# TYPE freightops_http_requests_total counter",
            ]
        )
        for (method, route, status_code), count in sorted(http_req.items()):
            lbl = _format_labels({"method": method, "route": route, "status": status_code})
            lines.append(f"freightops_http_requests_total{lbl} {count}")

        lines.extend(
            [
                "# HELP freightops_http_request_duration_seconds HTTP request latency histogram.",
                "# TYPE freightops_http_request_duration_seconds histogram",
            ]
        )
        for route in sorted(http_buckets):
            counts = http_buckets[route]
            for bound, bcount in zip(_HTTP_BUCKETS, counts, strict=True):
                lbl = _format_labels({"route": route, "le": _format_float(bound)})
                lines.append(f"freightops_http_request_duration_seconds_bucket{lbl} {bcount}")
            inf_lbl = _format_labels({"route": route, "le": "+Inf"})
            lines.append(
                f"freightops_http_request_duration_seconds_bucket{inf_lbl} {http_count[route]}"
            )
            r_lbl = _format_labels({"route": route})
            sum_val = _format_float(http_sum[route])
            lines.append(f"freightops_http_request_duration_seconds_sum{r_lbl} {sum_val}")
            lines.append(
                f"freightops_http_request_duration_seconds_count{r_lbl} {http_count[route]}"
            )

        lines.extend(
            [
                "# HELP freightops_model_gateway_duration_seconds Model gateway latency.",
                "# TYPE freightops_model_gateway_duration_seconds histogram",
            ]
        )
        for provider in sorted(gw_buckets):
            counts = gw_buckets[provider]
            for bound, bcount in zip(_MODEL_GATEWAY_BUCKETS, counts, strict=True):
                lbl = _format_labels({"provider": provider, "le": _format_float(bound)})
                lines.append(f"freightops_model_gateway_duration_seconds_bucket{lbl} {bcount}")
            inf_lbl = _format_labels({"provider": provider, "le": "+Inf"})
            lines.append(
                f"freightops_model_gateway_duration_seconds_bucket{inf_lbl} {gw_count[provider]}"
            )
            p_lbl = _format_labels({"provider": provider})
            gw_sum_val = _format_float(gw_sum[provider])
            lines.append(f"freightops_model_gateway_duration_seconds_sum{p_lbl} {gw_sum_val}")
            lines.append(
                f"freightops_model_gateway_duration_seconds_count{p_lbl} {gw_count[provider]}"
            )

        lines.extend(
            [
                "# HELP freightops_quarantine_blocked_total Files blocked by quarantine scanner.",
                "# TYPE freightops_quarantine_blocked_total counter",
            ]
        )
        for reason, count in sorted(quarantine_blocked.items()):
            lbl = _format_labels({"reason": reason})
            lines.append(f"freightops_quarantine_blocked_total{lbl} {count}")

        lines.extend(
            [
                "# HELP freightops_http_rate_limited_total Requests rejected by SEC-12 limits.",
                "# TYPE freightops_http_rate_limited_total counter",
            ]
        )
        for scope in _RATE_LIMIT_SCOPES:
            lbl = _format_labels({"scope": scope})
            lines.append(f"freightops_http_rate_limited_total{lbl} {rate_limited.get(scope, 0)}")

        lines.extend(
            [
                "# HELP freightops_ai_kill_switch_enabled AI kill switch state (1=active).",
                "# TYPE freightops_ai_kill_switch_enabled gauge",
                f"freightops_ai_kill_switch_enabled {1 if settings.ai_kill_switch_enabled else 0}",
                "# HELP freightops_jobs_dlq_total Exhausted jobs in dead_letter stage.",
                "# TYPE freightops_jobs_dlq_total gauge",
                f"freightops_jobs_dlq_total {dlq_total}",
                "# HELP freightops_tenant_ai_usage_month Monthly AI usage by tenant pseudonym.",
                "# TYPE freightops_tenant_ai_usage_month gauge",
            ]
        )
        for pseudo, (used, _) in sorted(tenant_quota.items()):
            lbl = _format_labels({"tenant_pseudonym": pseudo})
            lines.append(f"freightops_tenant_ai_usage_month{lbl} {used}")

        lines.extend(
            [
                "# HELP freightops_tenant_ai_quota_limit Monthly AI quota by tenant pseudonym.",
                "# TYPE freightops_tenant_ai_quota_limit gauge",
            ]
        )
        for pseudo, (_, limit) in sorted(tenant_quota.items()):
            lbl = _format_labels({"tenant_pseudonym": pseudo})
            lines.append(f"freightops_tenant_ai_quota_limit{lbl} {limit}")

        checked_out = 0
        pool_size = 0
        if engine is not None and getattr(engine, "pool", None) is not None:
            pool = engine.pool
            co_fn = getattr(pool, "checkedout", None)
            sz_fn = getattr(pool, "size", None)
            try:
                if callable(co_fn):
                    checked_out = int(co_fn())
                if callable(sz_fn):
                    pool_size = int(sz_fn())
            except Exception:
                checked_out = 0
                pool_size = 0

        lines.extend(
            [
                "# HELP freightops_db_pool_checked_out Active SQLAlchemy DB connections.",
                "# TYPE freightops_db_pool_checked_out gauge",
                f"freightops_db_pool_checked_out {checked_out}",
                "# HELP freightops_db_pool_size Configured SQLAlchemy connection pool size.",
                "# TYPE freightops_db_pool_size gauge",
                f"freightops_db_pool_size {pool_size}",
            ]
        )
        return "\n".join(lines) + "\n"


telemetry_registry = TelemetryRegistry()
