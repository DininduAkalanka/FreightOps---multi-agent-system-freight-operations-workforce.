"""Tenant-isolated FastAPI routes for quote submission, approvals, and P0 manual export."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.approvals.schemas import ApprovalDecisionIn, ApprovalOut, QuoteExportOut, QuoteSubmitIn
from app.approvals.service import (
    decide_approval,
    export_approved_quote,
    get_approval_detail,
    list_approvals,
    reject_outbound_send_in_p0,
    submit_quote_for_approval,
)
from app.auth.dependencies import TenantContext, get_db, get_settings_dep, require_roles
from app.core.config import Settings
from app.core.pagination import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT, CursorPage

router = APIRouter(tags=["approvals"])

_READ_ROLES = ("coordinator", "pricing_officer", "reviewer", "manager")
_SUBMIT_ROLES = ("coordinator", "pricing_officer", "manager")
_REVIEW_ROLES = ("reviewer", "manager")
_EXPORT_ROLES = ("coordinator", "pricing_officer", "reviewer", "manager")


@router.post(
    "/quotes/{quote_id}/submit",
    response_model=ApprovalOut,
    status_code=status.HTTP_201_CREATED,
)
def submit_quote_endpoint(
    quote_id: uuid.UUID,
    payload: QuoteSubmitIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_SUBMIT_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> ApprovalOut:
    """Submit exact current quote revision for distinct-reviewer approval."""
    trace_id = getattr(request.state, "trace_id", None)
    return submit_quote_for_approval(
        db,
        ctx=ctx,
        quote_id=quote_id,
        payload=payload,
        correlation_id=trace_id,
    )


@router.get("/approvals", response_model=CursorPage[ApprovalOut])
def list_approvals_endpoint(
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    decision: str | None = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
) -> CursorPage[ApprovalOut]:
    """List approval queue items for the active tenant."""
    return list_approvals(
        db,
        ctx=ctx,
        settings=settings,
        decision_filter=decision,
        cursor=cursor,
        limit=limit,
    )


@router.get("/approvals/{approval_id}", response_model=ApprovalOut)
def get_approval_endpoint(
    approval_id: uuid.UUID,
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> ApprovalOut:
    """Return single approval record."""
    return get_approval_detail(db, tenant_id=ctx.tenant_id, approval_id=approval_id)


@router.post("/approvals/{approval_id}/decision", response_model=ApprovalOut)
def decide_approval_endpoint(
    approval_id: uuid.UUID,
    payload: ApprovalDecisionIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_REVIEW_ROLES, require_mfa=True))],
    db: Annotated[Session, Depends(get_db)],
) -> ApprovalOut:
    """Approve or reject an exact hash-bound quote revision (MFA + distinct reviewer)."""
    trace_id = getattr(request.state, "trace_id", None)
    return decide_approval(
        db,
        ctx=ctx,
        approval_id=approval_id,
        payload=payload,
        correlation_id=trace_id,
    )


@router.get("/quotes/{quote_id}/export", response_model=QuoteExportOut)
def export_approved_quote_endpoint(
    quote_id: uuid.UUID,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_EXPORT_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> QuoteExportOut:
    """Export approved current non-expired quote draft (P0 manual export only)."""
    trace_id = getattr(request.state, "trace_id", None)
    return export_approved_quote(
        db,
        ctx=ctx,
        quote_id=quote_id,
        correlation_id=trace_id,
    )


@router.post("/quotes/{quote_id}/send", status_code=status.HTTP_403_FORBIDDEN)
def send_quote_disabled_endpoint(
    quote_id: uuid.UUID,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> None:
    """Explicitly reject outbound quote sending in P0 (TC-15)."""
    trace_id = getattr(request.state, "trace_id", None)
    reject_outbound_send_in_p0(
        db,
        ctx=ctx,
        quote_id=quote_id,
        settings=settings,
        correlation_id=trace_id,
    )
