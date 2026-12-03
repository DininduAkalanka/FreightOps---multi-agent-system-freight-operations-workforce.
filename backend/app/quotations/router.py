"""Tenant-isolated FastAPI routes for deterministic quote drafting and recalculation."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import TenantContext, get_db, get_settings_dep, require_roles
from app.core.config import Settings
from app.core.pagination import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT, CursorPage
from app.quotations.schemas import (
    QuoteCreateIn,
    QuoteDetailOut,
    QuoteRecalculateIn,
    QuoteSummaryOut,
)
from app.quotations.service import (
    create_quote,
    get_quote_detail,
    list_quotes,
    recalculate_quote,
)

router = APIRouter(tags=["quotations"])

_READ_ROLES = ("coordinator", "pricing_officer", "reviewer", "manager")
_WRITE_ROLES = ("coordinator", "pricing_officer", "manager")


@router.post(
    "/quotes",
    response_model=QuoteDetailOut,
    status_code=status.HTTP_201_CREATED,
)
def create_quote_endpoint(
    payload: QuoteCreateIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> QuoteDetailOut:
    """Create a deterministic quote revision (or clarification draft) from confirmed inquiry."""
    trace_id = getattr(request.state, "trace_id", None)
    return create_quote(
        db,
        ctx=ctx,
        payload=payload,
        idempotency_key=idempotency_key,
        correlation_id=trace_id,
    )


@router.get("/quotes", response_model=CursorPage[QuoteSummaryOut])
def list_quotes_endpoint(
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
) -> CursorPage[QuoteSummaryOut]:
    """List tenant quotes with signed cursor pagination."""
    return list_quotes(
        db,
        ctx=ctx,
        settings=settings,
        status_filter=status_filter,
        cursor=cursor,
        limit=limit,
    )


@router.get("/quotes/{quote_id}", response_model=QuoteDetailOut)
def get_quote_endpoint(
    quote_id: uuid.UUID,
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> QuoteDetailOut:
    """Return full quote revisions, itemized lines, and immutable payload hashes."""
    return get_quote_detail(db, tenant_id=ctx.tenant_id, quote_id=quote_id)


@router.post("/quotes/{quote_id}/recalculate", response_model=QuoteDetailOut)
def recalculate_quote_endpoint(
    quote_id: uuid.UUID,
    payload: QuoteRecalculateIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> QuoteDetailOut:
    """Recalculate quote into a new immutable revision preserving prior revisions."""
    trace_id = getattr(request.state, "trace_id", None)
    return recalculate_quote(
        db,
        ctx=ctx,
        quote_id=quote_id,
        payload=payload,
        correlation_id=trace_id,
    )
