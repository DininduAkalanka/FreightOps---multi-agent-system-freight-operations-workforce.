"""FastAPI application factory and M0 health/capability endpoints."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import Settings, get_settings
from app.core.database import check_database_connectivity
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, trace_id_ctx

logger = logging.getLogger("freightops.api")


def create_app(settings: Settings | None = None) -> FastAPI:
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

    app.state.settings = cfg

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            "If-Match",
            "X-Request-ID",
        ],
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
        try:
            response = await call_next(request)
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            response.headers["X-Request-ID"] = trace_id
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            logger.info(
                "http_request method=%s path=%s status=%s",
                request.method,
                request.url.path,
                response.status_code,
                extra={"event_code": "HTTP_REQUEST", "duration_ms": elapsed_ms},
            )
            return response
        finally:
            trace_id_ctx.reset(token)

    register_exception_handlers(app)

    @app.get("/healthz", tags=["system"])
    async def healthz() -> dict[str, str]:
        """Process liveness check (no external dependency probe)."""
        return {"status": "ok", "service": "freightops-api", "version": cfg.app_version}

    @app.get("/readyz", tags=["system"])
    def readyz() -> dict[str, object]:
        """Readiness check reporting database connectivity without exposing secrets."""
        db_ok = check_database_connectivity(cfg)
        return {
            "status": "ready" if db_ok else "degraded",
            "environment": cfg.app_env,
            "checks": {
                "database": "ok" if db_ok else "unavailable",
            },
        }

    @app.get("/api/v1/system/capabilities", tags=["system"])
    async def system_capabilities() -> dict[str, object]:
        """Return safe capability manifest distinguishing mocks and disabled P1/P2 scope."""
        gateway_mode = "disabled" if cfg.ai_kill_switch_enabled else cfg.model_gateway_mode
        return {
            "product": cfg.app_name,
            "version": cfg.app_version,
            "environment": cfg.app_env,
            "phase": "P0-M0",
            "adapters": {
                "oidc": cfg.oidc_mode,
                "model_gateway": gateway_mode,
            },
            "deferred_features": {
                "outbound_send": cfg.enable_outbound_send,
                "native_mail": cfg.enable_native_mail,
                "carrier_tracking": cfg.enable_carrier_tracking,
                "invoice_reconciliation": cfg.enable_invoice_reconciliation,
            },
        }

    return app


app = create_app()
