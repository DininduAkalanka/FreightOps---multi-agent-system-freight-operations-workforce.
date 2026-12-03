"""Scoped append-only audit reporting routes (/api/v1/audit)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.audit.models import AuditEvent
from app.auth.dependencies import TenantContext, get_db, get_settings_dep, require_roles
from app.core.config import Settings
from app.core.pagination import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    CursorPage,
    decode_cursor,
    encode_cursor,
)

router = APIRouter(tags=["audit"])


class AuditEventOut(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    actor_kind: str
    actor_id: str
    action: str
    resource_type: str
    resource_id: str
    correlation_id: str
    policy_result: str
    redacted_delta: dict[str, Any]
    created_at: datetime


@router.get("/audit", response_model=CursorPage[AuditEventOut])
def list_audit_events(
    cursor: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    ctx: TenantContext = Depends(require_roles("tenant_admin", "manager")),
    settings: Settings = Depends(get_settings_dep),
    db: Session = Depends(get_db),
) -> CursorPage[AuditEventOut]:
    """List tenant-scoped append-only audit events (FR-20, SEC-09)."""
    secret = settings.secret_key.get_secret_value()
    route = "/api/v1/audit"
    stmt = select(AuditEvent).where(AuditEvent.tenant_id == ctx.tenant_id)
    if cursor is not None:
        c_time, c_id = decode_cursor(
            cursor,
            secret=secret,
            expected_tenant_id=ctx.tenant_id,
            expected_route=route,
        )
        stmt = stmt.where(
            or_(
                AuditEvent.created_at < c_time,
                and_(AuditEvent.created_at == c_time, AuditEvent.id < c_id),
            )
        )
    stmt = stmt.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(limit + 1)
    rows = db.scalars(stmt).all()
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    next_cursor = None
    if has_more and page_rows:
        last = page_rows[-1]
        next_cursor = encode_cursor(
            secret=secret,
            tenant_id=ctx.tenant_id,
            route=route,
            created_at=last.created_at,
            item_id=last.id,
        )
    return CursorPage(
        items=[AuditEventOut.model_validate(r) for r in page_rows],
        next_cursor=next_cursor,
        has_more=has_more,
    )
