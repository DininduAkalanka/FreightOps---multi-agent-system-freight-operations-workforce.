"""Tenant-isolated FastAPI routes for Inquiry extraction, review, and confirmation."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import TenantContext, get_db, get_settings_dep, require_roles
from app.core.config import Settings
from app.core.errors import AppProblemError
from app.core.idempotency import IdempotencyKey, run_idempotent_create
from app.core.pagination import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT, CursorPage
from app.inquiries.schemas import (
    InquiryConfirmIn,
    InquiryCorrectionIn,
    InquiryDetailOut,
    InquirySummaryOut,
    ManualInquiryCreateIn,
)
from app.inquiries.service import (
    confirm_inquiry,
    correct_inquiry,
    create_manual_inquiry,
    extract_inquiry_from_email,
    get_inquiry_detail,
    list_inquiries,
)

router = APIRouter(tags=["inquiries"])

_READ_ROLES = ("coordinator", "pricing_officer", "reviewer", "manager")
_WRITE_ROLES = ("coordinator", "pricing_officer", "reviewer", "manager")


def _parse_if_match(if_match: str | None) -> int | None:
    if if_match is None or not if_match.strip():
        return None
    cleaned = if_match.strip()
    if cleaned.startswith("W/"):
        cleaned = cleaned[2:].strip()
    cleaned = cleaned.strip('"')
    try:
        parsed = int(cleaned)
    except ValueError as exc:
        raise AppProblemError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_IF_MATCH_HEADER",
            title="Invalid If-Match header",
            detail="If-Match must be a positive integer version or ETag.",
        ) from exc
    if parsed < 1:
        raise AppProblemError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_IF_MATCH_HEADER",
            title="Invalid If-Match header",
            detail="If-Match version must be >= 1.",
        )
    return parsed


@router.post(
    "/emails/{email_id}/extract",
    response_model=InquiryDetailOut,
    status_code=status.HTTP_201_CREATED,
)
def trigger_email_extraction_endpoint(
    email_id: uuid.UUID,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> InquiryDetailOut:
    """Run Inquiry classification & grounded extraction (or manual fallback if kill-switched)."""
    trace_id = getattr(request.state, "trace_id", None)
    return extract_inquiry_from_email(
        db,
        tenant_id=ctx.tenant_id,
        email_id=email_id,
        settings=settings,
        actor_user_id=ctx.user.id,
        correlation_id=trace_id,
    )


@router.post(
    "/inquiries",
    response_model=InquiryDetailOut,
    status_code=status.HTTP_201_CREATED,
)
def create_manual_inquiry_endpoint(
    payload: ManualInquiryCreateIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: IdempotencyKey = None,
) -> InquiryDetailOut:
    """Manually create an inquiry without invoking any AI gateway."""
    trace_id = getattr(request.state, "trace_id", None)
    return run_idempotent_create(
        db,
        tenant_id=ctx.tenant_id,
        actor_id=ctx.user.id,
        route="POST:/api/v1/inquiries",
        idempotency_key=idempotency_key,
        payload=payload,
        response_status=status.HTTP_201_CREATED,
        create=lambda: create_manual_inquiry(db, ctx=ctx, payload=payload, correlation_id=trace_id),
        load=lambda inquiry_id: get_inquiry_detail(
            db, tenant_id=ctx.tenant_id, inquiry_id=inquiry_id
        ),
    )


@router.get("/inquiries", response_model=CursorPage[InquirySummaryOut])
def list_inquiries_endpoint(
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
) -> CursorPage[InquirySummaryOut]:
    """List tenant inquiries with signed cursor pagination."""
    return list_inquiries(
        db,
        ctx=ctx,
        settings=settings,
        status_filter=status_filter,
        cursor=cursor,
        limit=limit,
    )


@router.get("/inquiries/{inquiry_id}", response_model=InquiryDetailOut)
def get_inquiry_endpoint(
    inquiry_id: uuid.UUID,
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> InquiryDetailOut:
    """Return full inquiry details, source email text, revisions, and verified evidence."""
    return get_inquiry_detail(db, tenant_id=ctx.tenant_id, inquiry_id=inquiry_id)


@router.patch("/inquiries/{inquiry_id}", response_model=InquiryDetailOut)
def correct_inquiry_endpoint(
    inquiry_id: uuid.UUID,
    payload: InquiryCorrectionIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> InquiryDetailOut:
    """Create a new immutable human-corrected revision preserving prior evidence & history."""
    trace_id = getattr(request.state, "trace_id", None)
    return correct_inquiry(
        db,
        ctx=ctx,
        inquiry_id=inquiry_id,
        payload=payload,
        if_match_version=_parse_if_match(if_match),
        correlation_id=trace_id,
    )


@router.post("/inquiries/{inquiry_id}/confirm", response_model=InquiryDetailOut)
def confirm_inquiry_endpoint(
    inquiry_id: uuid.UUID,
    payload: InquiryConfirmIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> InquiryDetailOut:
    """Explicitly confirm exact inquiry revision for downstream quoting."""
    trace_id = getattr(request.state, "trace_id", None)
    return confirm_inquiry(
        db,
        ctx=ctx,
        inquiry_id=inquiry_id,
        payload=payload,
        correlation_id=trace_id,
    )
