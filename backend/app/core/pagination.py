"""Bounded, opaque HMAC-signed cursor pagination (docs/03-architecture/api-contract.md)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import uuid
from datetime import datetime

from fastapi import status
from pydantic import BaseModel

from app.core.errors import AppProblemError

DEFAULT_PAGE_LIMIT = 25
MAX_PAGE_LIMIT = 100


class CursorPage[T](BaseModel):
    """Standard paginated envelope (`items`, `next_cursor`, `has_more`)."""

    items: list[T]
    next_cursor: str | None = None
    has_more: bool = False


def _sign(payload_b64: str, secret: str) -> str:
    return hmac.new(
        secret.encode("utf-8"),
        payload_b64.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def encode_cursor(
    *,
    secret: str,
    tenant_id: uuid.UUID,
    route: str,
    created_at: datetime,
    item_id: uuid.UUID,
    filter_fingerprint: str = "",
) -> str:
    """Encode an opaque, tenant- and route-bound signed cursor."""
    payload = {
        "t": str(tenant_id),
        "r": route,
        "f": filter_fingerprint,
        "c": created_at.isoformat(),
        "i": str(item_id),
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = _sign(payload_b64, secret)
    return f"{payload_b64}.{sig}"


def decode_cursor(
    cursor: str,
    *,
    secret: str,
    expected_tenant_id: uuid.UUID,
    expected_route: str,
    expected_filter_fingerprint: str = "",
) -> tuple[datetime, uuid.UUID]:
    """Verify signature, tenant, route, and filter binding; return (created_at, id)."""
    try:
        payload_b64, provided_sig = cursor.split(".", 1)
    except ValueError as exc:
        raise AppProblemError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_CURSOR",
            title="Invalid pagination cursor",
            detail="The supplied pagination cursor is malformed.",
        ) from exc

    expected_sig = _sign(payload_b64, secret)
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise AppProblemError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_CURSOR",
            title="Invalid pagination cursor",
            detail="The supplied pagination cursor failed integrity verification.",
        )

    padded = payload_b64 + "=" * (-len(payload_b64) % 4)
    try:
        decoded = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        if (
            decoded.get("t") != str(expected_tenant_id)
            or decoded.get("r") != expected_route
            or decoded.get("f") != expected_filter_fingerprint
        ):
            raise ValueError("Cursor scope mismatch")
        created_at = datetime.fromisoformat(decoded["c"])
        item_id = uuid.UUID(decoded["i"])
        return created_at, item_id
    except Exception as exc:
        raise AppProblemError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_CURSOR",
            title="Invalid pagination cursor",
            detail="The supplied pagination cursor is invalid for this query.",
        ) from exc
