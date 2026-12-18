"""FastAPI routes for P2 Decimal invoice reconciliation variance engine (FR-27, TC-26)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import TenantContext, get_db, get_settings_dep, require_roles
from app.core.config import Settings
from app.core.idempotency import IdempotencyKey, run_idempotent_create
from app.finance.schemas import (
    InvoiceReconciliationAckIn,
    InvoiceReconciliationCreateIn,
    InvoiceReconciliationListOut,
    InvoiceReconciliationOut,
)
from app.finance.service import (
    acknowledge_invoice_reconciliation,
    get_invoice_reconciliation,
    list_invoice_reconciliations,
    reconcile_invoice_against_quote,
)

router = APIRouter(prefix="/finance", tags=["finance-reconciliation"])

_FINANCE_READ_ROLES = ("coordinator", "pricing_officer", "reviewer", "manager", "tenant_admin")
_FINANCE_WRITE_ROLES = ("pricing_officer", "reviewer", "manager", "tenant_admin")
_FINANCE_ACK_ROLES = ("reviewer", "manager", "tenant_admin")


@router.post(
    "/reconciliations",
    response_model=InvoiceReconciliationOut,
    status_code=status.HTTP_201_CREATED,
)
def create_invoice_reconciliation_endpoint(
    payload: InvoiceReconciliationCreateIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_FINANCE_WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    idempotency_key: IdempotencyKey = None,
) -> InvoiceReconciliationOut:
    """Compare vendor invoice lines against approved quote (never authorizes payment)."""
    return run_idempotent_create(
        db,
        tenant_id=ctx.tenant_id,
        actor_id=ctx.user.id,
        route="POST:/api/v1/finance/reconciliations",
        idempotency_key=idempotency_key,
        payload=payload,
        response_status=status.HTTP_201_CREATED,
        create=lambda: reconcile_invoice_against_quote(
            db,
            settings=settings,
            ctx=ctx,
            payload=payload,
            correlation_id=getattr(request.state, "trace_id", None),
        ),
        load=lambda reconciliation_id: get_invoice_reconciliation(
            db, settings=settings, ctx=ctx, reconciliation_id=reconciliation_id
        ),
    )


@router.get("/reconciliations", response_model=InvoiceReconciliationListOut)
def list_invoice_reconciliations_endpoint(
    ctx: Annotated[TenantContext, Depends(require_roles(*_FINANCE_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> InvoiceReconciliationListOut:
    """List tenant invoice variance records."""
    return list_invoice_reconciliations(db, settings=settings, ctx=ctx)


@router.post(
    "/reconciliations/{reconciliation_id}/acknowledge",
    response_model=InvoiceReconciliationOut,
)
def acknowledge_reconciliation_endpoint(
    reconciliation_id: uuid.UUID,
    payload: InvoiceReconciliationAckIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_FINANCE_ACK_ROLES, require_mfa=True))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> InvoiceReconciliationOut:
    """Acknowledge variance review note with MFA (never triggers or approves payment)."""
    return acknowledge_invoice_reconciliation(
        db,
        settings=settings,
        ctx=ctx,
        reconciliation_id=reconciliation_id,
        payload=payload,
        correlation_id=getattr(request.state, "trace_id", None),
    )
