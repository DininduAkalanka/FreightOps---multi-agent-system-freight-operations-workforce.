"""Append-only audit trail service with recursive sensitive-field redaction (SEC-09)."""

from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.audit.models import AuditEvent
from app.core.logging import trace_id_ctx

_SENSITIVE_KEY_TOKENS = (
    "secret",
    "token",
    "password",
    "authorization",
    "api_key",
    "access_key",
    "signed_url",
    "raw_body",
    "prompt",
)
_INLINE_SECRET_RX = re.compile(
    r"(?i)(bearer\s+[a-z0-9\-._~+/]+=*|secret[=:]\s*\S+|token[=:]\s*\S+|password[=:]\s*\S+)"
)


def redact_audit_value(value: Any, *, key_hint: str = "") -> Any:
    """Recursively mask sensitive keys and inline bearer/secret patterns."""
    if key_hint and any(tok in key_hint.lower() for tok in _SENSITIVE_KEY_TOKENS):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {
            str(k): redact_audit_value(v, key_hint=str(k))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact_audit_value(item) for item in value]
    if isinstance(value, str):
        return _INLINE_SECRET_RX.sub("[REDACTED]", value)[:500]
    return value


def record_audit_event(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_kind: str,
    actor_id: str,
    action: str,
    resource_type: str,
    resource_id: str,
    policy_result: str,
    delta: dict[str, Any] | None = None,
    correlation_id: str | None = None,
) -> AuditEvent:
    """Append an immutable, redacted audit event within the current transaction."""
    safe_delta = redact_audit_value(delta or {})
    event = AuditEvent(
        tenant_id=tenant_id,
        id=uuid.uuid4(),
        actor_kind=actor_kind,
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        correlation_id=correlation_id or trace_id_ctx.get(),
        policy_result=policy_result,
        redacted_delta=safe_delta if isinstance(safe_delta, dict) else {},
    )
    session.add(event)
    return event
