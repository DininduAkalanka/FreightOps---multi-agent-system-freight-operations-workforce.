"""FastAPI routes for P1 flag-gated approved outbound quote dispatch (FR-26, TC-25)."""

from __future__ import annotations

import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Body, Depends, Header, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import TenantContext, get_db, get_settings_dep, require_roles
from app.core.config import Settings
from app.integrations.outbound import OutboundDispatchPort
from app.outbound.schemas import (
    OutboundEffectListOut,
    OutboundEffectOut,
    OutboundEffectReconcileIn,
    QuoteOutboundSendIn,
)
from app.outbound.service import (
    execute_quote_outbound_send,
    list_quote_outbound_effects,
    reconcile_outbound_effect,
)

router = APIRouter(tags=["outbound"])

_SEND_ROLES = ("coordinator", "pricing_officer", "reviewer", "manager")
_RECONCILE_ROLES = ("reviewer", "manager", "tenant_admin")


def _get_optional_dispatcher(request: Request) -> OutboundDispatchPort | None:
    return cast(
        OutboundDispatchPort | None,
        getattr(request.app.state, "outbound_dispatcher", None),
    )


@router.post(
    "/quotes/{quote_id}/send",
    response_model=OutboundEffectOut,
    status_code=status.HTTP_201_CREATED,
)
def send_approved_quote_endpoint(
    quote_id: uuid.UUID,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_SEND_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    payload: Annotated[QuoteOutboundSendIn | None, Body()] = None,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> OutboundEffectOut:
    """Execute hash-bound approved quote dispatch when ENABLE_OUTBOUND_SEND=true."""
    return execute_quote_outbound_send(
        db,
        settings=settings,
        ctx=ctx,
        quote_id=quote_id,
        payload=payload,
        dispatcher=_get_optional_dispatcher(request),
        idempotency_key=idempotency_key,
        correlation_id=getattr(request.state, "trace_id", None),
    )


@router.get(
    "/quotes/{quote_id}/outbound-effects",
    response_model=OutboundEffectListOut,
)
def list_quote_outbound_effects_endpoint(
    quote_id: uuid.UUID,
    ctx: Annotated[TenantContext, Depends(require_roles(*_SEND_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> OutboundEffectListOut:
    """Return immutable outbound effect records for a quote."""
    return list_quote_outbound_effects(db, ctx=ctx, quote_id=quote_id)


@router.post(
    "/outbound-effects/{effect_id}/reconcile",
    response_model=OutboundEffectOut,
)
def reconcile_outbound_effect_endpoint(
    effect_id: uuid.UUID,
    payload: OutboundEffectReconcileIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_RECONCILE_ROLES, require_mfa=True))],
    db: Annotated[Session, Depends(get_db)],
) -> OutboundEffectOut:
    """Reconcile an UNKNOWN_EFFECT frozen outbound record via MFA reviewer/manager."""
    return reconcile_outbound_effect(
        db,
        ctx=ctx,
        effect_id=effect_id,
        payload=payload,
        correlation_id=getattr(request.state, "trace_id", None),
    )
