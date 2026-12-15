"""FastAPI application factory and M2 modular monolith wiring."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.engine import Engine

from app.approvals.router import router as approvals_router
from app.audit.router import router as audit_router
from app.auth.router import create_mock_auth_router
from app.auth.router import router as auth_router
from app.core.body_limit import BodySizeLimitMiddleware
from app.core.config import Settings, get_settings
from app.core.database import (
    build_engine,
    build_session_factory,
    check_database_connectivity,
)
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, trace_id_ctx
from app.core.rate_limit import RateLimitMiddleware, TokenBucketRateLimiter
from app.core.telemetry import telemetry_registry
from app.customers.router import router as customers_router
from app.documents.router import router as documents_router
from app.documents.storage import ObjectStoragePort, build_storage_adapter
from app.exceptions.router import router as exceptions_router
from app.finance.router import router as finance_router
from app.inbox.router import router as inbox_router
from app.inquiries.router import router as inquiries_router
from app.knowledge.router import router as knowledge_router
from app.native_mail.router import router as native_mail_router
from app.organizations.router import router as organizations_router
from app.outbound.router import router as outbound_router
from app.privacy.router import router as privacy_router
from app.quotations.router import router as quotations_router
from app.rates.router import router as rates_router
from app.shipments.router import router as shipments_router
from app.tracking.router import router as tracking_router
from app.usage.router import router as usage_router
from app.workflows.router import router as workflows_router

logger = logging.getLogger("freightops.api")


def create_app(
    settings: Settings | None = None,
    *,
    engine: Engine | None = None,
    object_storage: ObjectStoragePort | None = None,
) -> FastAPI:
    """Create and configure the FreightOps AI FastAPI modular monolith."""
    cfg = settings or get_settings()
    configure_logging(
        level=cfg.log_level,
        service_name="freightops-api",
        environment=cfg.app_env,
    )

    app = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        docs_url="/api/docs" if cfg.app_env in {"local", "test"} else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if cfg.app_env in {"local", "test"} else None,
    )

    db_engine = engine or build_engine(cfg)
    storage = object_storage or build_storage_adapter(cfg)
    app.state.settings = cfg
    app.state.db_engine = db_engine
    app.state.session_factory = build_session_factory(db_engine)
    app.state.object_storage = storage

    # Registered first so it runs innermost: oversized requests still use up the rate limit.
    app.add_middleware(BodySizeLimitMiddleware, settings=cfg)

    # SEC-12: registered before CORS so it runs inside CORS and correlation middleware,
    # letting 429 responses carry CORS, X-Request-ID and security headers.
    if cfg.rate_limit_enabled:
        limiter = TokenBucketRateLimiter(max_tracked_keys=cfg.rate_limit_max_tracked_clients)
        app.state.rate_limiter = limiter
        app.add_middleware(RateLimitMiddleware, settings=cfg, limiter=limiter)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            "If-Match",
            "X-Request-ID",
            "X-Tenant-ID",
            "X-Upload-Token",
        ],
        expose_headers=["Retry-After", "X-Request-ID"],
    )

    @app.middleware("http")
    async def correlation_and_security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        incoming_id = request.headers.get("X-Request-ID", "").strip()
        trace_id = incoming_id[:64] if incoming_id else str(uuid.uuid4())
        request.state.trace_id = trace_id
        token = trace_id_ctx.set(trace_id)
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            response.headers["X-Request-ID"] = trace_id
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            response.headers["Permissions-Policy"] = (
                "camera=(), microphone=(), geolocation=()"
            )
            if request.url.path.startswith("/api/"):
                response.headers.setdefault("Cache-Control", "no-store")
            logger.info(
                "http_request method=%s path=%s status=%s",
                request.method,
                request.url.path,
                response.status_code,
                extra={
                    "event_code": "HTTP_REQUEST",
                    "duration_ms": elapsed_ms,
                    "tenant_pseudonym": getattr(request.state, "tenant_pseudonym", "-"),
                },
            )
            return response
        finally:
            route_obj = request.scope.get("route")
            route_tpl = getattr(route_obj, "path", None) or "unmatched"
            telemetry_registry.record_http_request(
                method=request.method,
                route=str(route_tpl),
                status_code=status_code,
                duration_seconds=time.perf_counter() - started,
            )
            trace_id_ctx.reset(token)

    register_exception_handlers(app)

    @app.get("/healthz", tags=["system"])
    @app.get("/health/live", tags=["system"])
    async def healthz() -> dict[str, str]:
        """Process liveness check (no external dependency probe)."""
        return {"status": "ok", "service": "freightops-api", "version": cfg.app_version}

    @app.get("/readyz", tags=["system"])
    @app.get("/health/ready", tags=["system"])
    def readyz() -> dict[str, object]:
        """Readiness check reporting database connectivity without exposing secrets."""
        db_ok = check_database_connectivity(cfg, engine=db_engine)
        return {
            "status": "ready" if db_ok else "degraded",
            "environment": cfg.app_env,
            "checks": {
                "database": "ok" if db_ok else "unavailable",
            },
        }

    @app.get("/metrics/prometheus", tags=["system"])
    def prometheus_metrics() -> Response:
        """Expose dependency-free Prometheus/OpenMetrics 0.0.4 SLO and security metrics."""
        payload = telemetry_registry.render_prometheus(settings=cfg, engine=db_engine)
        return Response(
            content=payload,
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    @app.get("/api/v1/system/capabilities", tags=["system"])
    async def system_capabilities() -> dict[str, object]:
        """Return safe capability manifest distinguishing mocks and disabled P1/P2 scope."""
        gateway_mode = "disabled" if cfg.ai_kill_switch_enabled else cfg.model_gateway_mode
        p1_active = (
            cfg.enable_knowledge_rag
            or cfg.enable_outbound_send
            or cfg.enable_native_mail
            or cfg.enable_carrier_tracking
        )
        p2_active = cfg.enable_invoice_reconciliation
        return {
            "product": cfg.app_name,
            "version": cfg.app_version,
            "environment": cfg.app_env,
            "phase": (
                "P2"
                if p2_active
                else "P1"
                if (
                    cfg.enable_knowledge_rag
                    and cfg.enable_outbound_send
                    and cfg.enable_native_mail
                    and cfg.enable_carrier_tracking
                )
                else "P1-RAG"
                if (
                    cfg.enable_knowledge_rag
                    and not cfg.enable_outbound_send
                    and not cfg.enable_native_mail
                    and not cfg.enable_carrier_tracking
                )
                else "P1-OUTBOUND"
                if (
                    cfg.enable_outbound_send
                    and not cfg.enable_knowledge_rag
                    and not cfg.enable_native_mail
                    and not cfg.enable_carrier_tracking
                )
                else "P1"
                if p1_active
                else "P0-M7"
            ),
            "adapters": {
                "oidc": cfg.oidc_mode,
                "storage": cfg.storage_mode,
                "model_gateway": gateway_mode,
                "outbound_dispatch": (
                    cfg.outbound_provider_mode if cfg.enable_outbound_send else "disabled"
                ),
                "native_mail": (
                    cfg.native_mail_provider_mode if cfg.enable_native_mail else "disabled"
                ),
                "carrier_tracking": (
                    cfg.carrier_tracking_provider_mode
                    if cfg.enable_carrier_tracking
                    else "disabled"
                ),
            },
            "p1_capabilities": {
                "knowledge_rag": cfg.enable_knowledge_rag,
                "outbound_send": cfg.enable_outbound_send,
                "native_mail": cfg.enable_native_mail,
                "carrier_tracking": cfg.enable_carrier_tracking,
            },
            "p2_capabilities": {
                "invoice_reconciliation": cfg.enable_invoice_reconciliation,
            },
            "deferred_features": {
                "outbound_send": cfg.enable_outbound_send,
                "native_mail": cfg.enable_native_mail,
                "carrier_tracking": cfg.enable_carrier_tracking,
                "invoice_reconciliation": cfg.enable_invoice_reconciliation,
            },
        }

    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(organizations_router, prefix="/api/v1")
    app.include_router(inbox_router, prefix="/api/v1")
    app.include_router(inquiries_router, prefix="/api/v1")
    app.include_router(rates_router, prefix="/api/v1")
    app.include_router(quotations_router, prefix="/api/v1")
    app.include_router(approvals_router, prefix="/api/v1")
    app.include_router(outbound_router, prefix="/api/v1")
    app.include_router(customers_router, prefix="/api/v1")
    app.include_router(shipments_router, prefix="/api/v1")
    app.include_router(tracking_router, prefix="/api/v1")
    app.include_router(exceptions_router, prefix="/api/v1")
    app.include_router(finance_router, prefix="/api/v1")
    app.include_router(usage_router, prefix="/api/v1")
    app.include_router(privacy_router, prefix="/api/v1")
    app.include_router(documents_router, prefix="/api/v1")
    app.include_router(workflows_router, prefix="/api/v1")
    app.include_router(knowledge_router, prefix="/api/v1")
    app.include_router(native_mail_router, prefix="/api/v1")
    app.include_router(audit_router, prefix="/api/v1")

    if cfg.app_env in {"local", "test"} and cfg.oidc_mode == "mock":
        app.include_router(create_mock_auth_router(), prefix="/api/v1")

    return app


app = create_app()
