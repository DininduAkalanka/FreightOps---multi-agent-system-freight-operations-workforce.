"""Structured JSON logging with correlation IDs and sensitive-token redaction."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

trace_id_ctx: ContextVar[str] = ContextVar("trace_id", default="-")
tenant_pseudonym_ctx: ContextVar[str] = ContextVar("tenant_pseudonym", default="-")

_SECRET_PATTERN = re.compile(
    r"(?i)(bearer\s+[a-z0-9\-._~+/]+=*|secret[=:]\s*\S+|token[=:]\s*\S+"
    r"|password[=:]\s*\S+|api[_-]?key[=:]\s*\S+)"
)


class StructuredJsonFormatter(logging.Formatter):
    """Emit single-line JSON logs with secret redaction and correlation IDs."""

    def __init__(self, *, service_name: str, environment: str) -> None:
        super().__init__()
        self.service_name = service_name
        self.environment = environment

    def format(self, record: logging.LogRecord) -> str:
        message = _SECRET_PATTERN.sub("[REDACTED]", record.getMessage())
        tenant_pseudonym = getattr(record, "tenant_pseudonym", None) or tenant_pseudonym_ctx.get()
        payload: dict[str, Any] = {
            "timestamp": datetime.now(tz=UTC).isoformat(),
            "level": record.levelname,
            "service": self.service_name,
            "environment": self.environment,
            "logger": record.name,
            "trace_id": trace_id_ctx.get(),
            "tenant_pseudonym": tenant_pseudonym,
            "message": message,
        }
        event_code = getattr(record, "event_code", None)
        if event_code:
            payload["event_code"] = event_code
        duration_ms = getattr(record, "duration_ms", None)
        if duration_ms is not None:
            payload["duration_ms"] = duration_ms
        return json.dumps(payload, separators=(",", ":"))


def pseudonymize_tenant_id(tenant_id: uuid.UUID | str) -> str:
    """Return non-reversible 12-char SHA-256 tenant pseudonym safe for metrics/logs."""
    return hashlib.sha256(str(tenant_id).encode("utf-8")).hexdigest()[:12]


def configure_logging(*, level: str, service_name: str, environment: str) -> None:
    """Configure root logger for structured JSON output without leaking secrets."""
    handler = logging.StreamHandler()
    handler.setFormatter(
        StructuredJsonFormatter(service_name=service_name, environment=environment)
    )
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)
