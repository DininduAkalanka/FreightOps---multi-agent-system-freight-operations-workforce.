"""Flag-gated outbound quotation executor with hash/MFA revalidation & UNKNOWN_EFFECT freeze."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.approvals.models import Approval
from app.audit.service import record_audit_event
from app.auth.dependencies import TenantContext
from app.core.config import Settings
from app.core.errors import AppProblemError, FieldErrorDetail
from app.integrations.outbound import (
    OutboundDispatchPort,
    OutboundDispatchRequest,
    build_outbound_dispatcher,
)
from app.organizations.models import Membership, User
from app.outbound.models import FROZEN_OR_TERMINAL_SENT_STATES, OutboundEffect
from app.outbound.schemas import (
    OutboundEffectListOut,
    OutboundEffectOut,
    OutboundEffectReconcileIn,
    QuoteOutboundSendIn,
)
from app.quotations.models import Quote, QuoteLine, QuoteRevision
from app.quotations.pricing import quantize_money

_EMAIL_RX = re.compile(r"^[^@\s\r\n]+@[^@\s\r\n]+\.[^@\s\r\n]+$")


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _serialize_effect(row: OutboundEffect) -> OutboundEffectOut:
    return OutboundEffectOut(
        id=row.id,
        tenant_id=row.tenant_id,
        quote_id=row.quote_id,
        quote_revision_id=row.quote_revision_id,
        approval_id=row.approval_id,
        revision=row.revision,
        payload_hash=row.payload_hash,
        effect_hash=row.effect_hash,
        recipient_email=row.recipient_email,
        channel=row.channel,
        idempotency_key=row.idempotency_key,
        state=row.state,
        provider_name=row.provider_name,
        provider_event_id=row.provider_event_id,
        error_code=row.error_code,
        error_detail=row.error_detail,
        initiated_by_user_id=row.initiated_by_user_id,
        reconciled_by_user_id=row.reconciled_by_user_id,
        reconciliation_note=row.reconciliation_note,
        reconciled_at=row.reconciled_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        version=row.version,
    )


def _compute_effect_hash(
    *,
    tenant_id: uuid.UUID,
    quote_id: uuid.UUID,
    revision: int,
    payload_hash: str,
    approval_id: uuid.UUID,
    recipient_email: str,
    channel: str,
) -> str:
    canonical = json.dumps(
        {
            "tenant_id": str(tenant_id),
            "quote_id": str(quote_id),
            "revision": revision,
            "payload_hash": payload_hash,
            "approval_id": str(approval_id),
            "recipient_email": recipient_email.lower(),
            "channel": channel,
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _validate_recipient_email(raw_email: str) -> str:
    cleaned = raw_email.strip()
    if "\r" in cleaned or "\n" in cleaned or not _EMAIL_RX.match(cleaned):
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVALID_RECIPIENT_EMAIL",
            title="Invalid recipient email",
            detail="Recipient email must be a valid single address without header characters.",
            errors=[FieldErrorDetail(field="recipient_email", reason="invalid_format")],
        )
    return cleaned.lower()


def execute_quote_outbound_send(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
    quote_id: uuid.UUID,
    payload: QuoteOutboundSendIn | None,
    dispatcher: OutboundDispatchPort | None = None,
    idempotency_key: str | None = None,
    now_override: datetime | None = None,
    correlation_id: str | None = None,
) -> OutboundEffectOut:
    """Validate flag, immutable approval hash, active membership & send approved quote."""
    if not settings.enable_outbound_send:
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="user",
            actor_id=str(ctx.user.id),
            action="quote.send_blocked_p0",
            resource_type="quote",
            resource_id=str(quote_id),
            policy_result="denied",
            delta={"reason": "outbound_send_disabled_in_p0"},
            correlation_id=correlation_id,
        )
        db.commit()
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="FEATURE_DISABLED_IN_P0",
            title="Outbound send is disabled in P0",
            detail="External send integration is gated off; use approved manual export.",
        )

    if payload is None:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="OUTBOUND_PAYLOAD_REQUIRED",
            title="Outbound dispatch payload required",
            detail="Provide recipient_email and expected_payload_hash to dispatch quote.",
        )

    recipient_email = _validate_recipient_email(payload.recipient_email)

    quote = db.scalar(select(Quote).where(Quote.tenant_id == ctx.tenant_id, Quote.id == quote_id))
    if quote is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="QUOTE_NOT_FOUND",
            title="Quote not found",
            detail="No quote exists in the active tenant with that identifier.",
        )

    rev = db.scalar(
        select(QuoteRevision).where(
            QuoteRevision.tenant_id == ctx.tenant_id,
            QuoteRevision.quote_id == quote.id,
            QuoteRevision.revision == quote.current_revision,
        )
    )
    if rev is None or quote.status != "approved" or rev.status != "approved":
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="QUOTE_NOT_APPROVED",
            title="Approved current revision required before send",
            detail="Only the current human-approved quote revision may be dispatched.",
        )

    # 1. Check UNKNOWN_EFFECT freeze or idempotent replay BEFORE touching provider (TC-25).
    frozen_effect = db.scalar(
        select(OutboundEffect).where(
            OutboundEffect.tenant_id == ctx.tenant_id,
            OutboundEffect.quote_revision_id == rev.id,
            OutboundEffect.state == "unknown_effect_frozen",
        )
    )
    if frozen_effect is not None:
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="user",
            actor_id=str(ctx.user.id),
            action="quote.send_blocked_unknown_effect",
            resource_type="outbound_effect",
            resource_id=str(frozen_effect.id),
            policy_result="denied",
            delta={"quote_id": str(quote.id), "revision": rev.revision},
            correlation_id=correlation_id,
        )
        db.commit()
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="UNKNOWN_EFFECT_FROZEN",
            title="Outbound dispatch frozen pending reconciliation",
            detail=(
                "A prior outbound attempt for this quote revision timed out with unknown effect "
                f"(effect {frozen_effect.id}). Reconcile outcome with MFA before retrying."
            ),
        )

    idem_key = (
        idempotency_key.strip()[:128]
        if idempotency_key and idempotency_key.strip()
        else f"rev-{rev.revision}-{payload.expected_payload_hash[:16]}"
    )
    replay = db.scalar(
        select(OutboundEffect).where(
            OutboundEffect.tenant_id == ctx.tenant_id,
            OutboundEffect.quote_id == quote.id,
            OutboundEffect.idempotency_key == idem_key,
        )
    )
    if replay is not None and replay.state in {"sent", "reconciled_sent"}:
        return _serialize_effect(replay)

    existing_sent = db.scalar(
        select(OutboundEffect).where(
            OutboundEffect.tenant_id == ctx.tenant_id,
            OutboundEffect.quote_revision_id == rev.id,
            OutboundEffect.recipient_email == recipient_email,
            OutboundEffect.state.in_(list(FROZEN_OR_TERMINAL_SENT_STATES)),
        )
    )
    if existing_sent is not None:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="OUTBOUND_ALREADY_SENT",
            title="Approved revision already dispatched",
            detail="An active or confirmed outbound dispatch already exists for this recipient.",
        )

    # 2. Re-verify immutable approval hash, distinct active reviewer, and expiry (SEC-08).
    approval = db.scalar(
        select(Approval)
        .where(
            Approval.tenant_id == ctx.tenant_id,
            Approval.quote_id == quote.id,
            Approval.quote_revision_id == rev.id,
            Approval.decision == "approved",
        )
        .order_by(Approval.decided_at.desc())
    )
    if approval is None or approval.reviewer_id is None or approval.decided_at is None:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="APPROVAL_RECORD_MISSING",
            title="Matching approval record missing",
            detail="Approved quote revision requires a valid immutable approval decision.",
        )

    if (
        payload.expected_payload_hash != rev.payload_hash
        or approval.payload_hash != rev.payload_hash
    ):
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="user",
            actor_id=str(ctx.user.id),
            action="quote.send_hash_mismatch",
            resource_type="quote",
            resource_id=str(quote.id),
            policy_result="denied",
            delta={"revision": rev.revision, "reason": "payload_or_approval_hash_mismatch"},
            correlation_id=correlation_id,
        )
        db.commit()
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="PAYLOAD_HASH_MISMATCH",
            title="Approval hash mismatch",
            detail="Quote or approval hash changed or mismatches submitted expected_payload_hash.",
        )

    if (
        approval.reviewer_id == quote.created_by_user_id
        or approval.reviewer_id == approval.requested_by_user_id
    ):
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="SEPARATION_OF_DUTIES_VIOLATION",
            title="Invalid dual-control approval",
            detail="Approval reviewer cannot match quote creator or submitter.",
        )

    reviewer_membership = db.scalar(
        select(Membership).where(
            Membership.tenant_id == ctx.tenant_id,
            Membership.user_id == approval.reviewer_id,
            Membership.status == "active",
        )
    )
    reviewer_user = db.scalar(
        select(User).where(User.id == approval.reviewer_id, User.status == "active")
    )
    if reviewer_membership is None or reviewer_user is None:
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="APPROVER_MEMBERSHIP_REVOKED",
            title="Approver membership no longer active",
            detail="Approving reviewer's access is inactive or revoked; re-approval required.",
        )

    now = now_override or datetime.now(tz=UTC)
    if _as_utc(rev.expires_at) <= now or _as_utc(approval.expires_at) <= now:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="APPROVAL_EXPIRED",
            title="Approved quotation has expired",
            detail="Recalculate and obtain fresh MFA approval before sending.",
        )

    lines = list(
        db.scalars(
            select(QuoteLine)
            .where(QuoteLine.tenant_id == ctx.tenant_id, QuoteLine.quote_revision_id == rev.id)
            .order_by(QuoteLine.line_order.asc())
        ).all()
    )
    recomputed_total = quantize_money(
        sum((Decimal(str(ln.amount)) for ln in lines), Decimal("0")),
        rev.currency,
    )
    recomputed_subtotal = quantize_money(
        sum((Decimal(str(ln.amount)) for ln in lines if ln.charge_code != "TAX"), Decimal("0")),
        rev.currency,
    )
    if (
        not lines
        or recomputed_subtotal != quantize_money(Decimal(str(rev.subtotal)), rev.currency)
        or recomputed_total != quantize_money(Decimal(str(rev.total)), rev.currency)
    ):
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="PAYLOAD_HASH_MISMATCH",
            title="Quote line integrity mismatch",
            detail=(
                "Persisted quote line amounts no longer reconcile with approved revision totals."
            ),
        )

    # 3. Persist pending OutboundEffect lock before executing external adapter.
    effect_hash = _compute_effect_hash(
        tenant_id=ctx.tenant_id,
        quote_id=quote.id,
        revision=rev.revision,
        payload_hash=rev.payload_hash,
        approval_id=approval.id,
        recipient_email=recipient_email,
        channel=payload.channel,
    )
    active_dispatcher = dispatcher or build_outbound_dispatcher(settings)
    effect = OutboundEffect(
        tenant_id=ctx.tenant_id,
        id=uuid.uuid4(),
        quote_id=quote.id,
        quote_revision_id=rev.id,
        approval_id=approval.id,
        revision=rev.revision,
        payload_hash=rev.payload_hash,
        effect_hash=effect_hash,
        recipient_email=recipient_email,
        channel=payload.channel,
        idempotency_key=idem_key,
        state="pending",
        provider_name=settings.outbound_provider_mode,
        initiated_by_user_id=ctx.user.id,
    )
    db.add(effect)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="OUTBOUND_CONFLICT",
            title="Concurrent outbound dispatch blocked",
            detail="Another outbound dispatch with this idempotency key or revision is active.",
        ) from exc

    subject = (
        payload.subject.strip()[:200]
        if payload.subject and payload.subject.strip()
        else f"FreightOps Quotation {quote.id} (Rev {rev.revision})"
    )
    dispatch_req = OutboundDispatchRequest(
        tenant_id=ctx.tenant_id,
        correlation_id=correlation_id,
        effect_id=effect.id,
        idempotency_key=idem_key,
        quote_id=quote.id,
        revision=rev.revision,
        payload_hash=rev.payload_hash,
        effect_hash=effect_hash,
        recipient_email=recipient_email,
        channel=payload.channel,
        subject=subject,
        body_text=rev.draft_text,
        timeout_seconds=settings.outbound_timeout_seconds,
    )
    result = active_dispatcher.dispatch(dispatch_req)

    effect.provider_name = result.provider_name
    effect.updated_at = result.recorded_at
    effect.version += 1

    if result.outcome == "SENT":
        effect.state = "sent"
        effect.provider_event_id = result.provider_event_id
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="user",
            actor_id=str(ctx.user.id),
            action="quote.sent",
            resource_type="outbound_effect",
            resource_id=str(effect.id),
            policy_result="allowed",
            delta={
                "quote_id": str(quote.id),
                "revision": rev.revision,
                "payload_hash": rev.payload_hash,
                "provider_event_id": result.provider_event_id,
            },
            correlation_id=correlation_id,
        )
        db.commit()
        db.refresh(effect)
        return _serialize_effect(effect)

    if result.outcome == "UNKNOWN_EFFECT":
        effect.state = "unknown_effect_frozen"
        effect.error_code = result.error_code or "TIMEOUT_UNKNOWN_EFFECT"
        effect.error_detail = (result.error_detail or "Provider timed out.")[:500]
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="system",
            actor_id=result.provider_name,
            action="outbound.unknown_effect_frozen",
            resource_type="outbound_effect",
            resource_id=str(effect.id),
            policy_result="frozen",
            delta={
                "quote_id": str(quote.id),
                "revision": rev.revision,
                "error_code": effect.error_code,
            },
            correlation_id=correlation_id,
        )
        db.commit()
        raise AppProblemError(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            code="OUTBOUND_UNKNOWN_EFFECT",
            title="Outbound outcome unknown; dispatch frozen",
            detail=(
                f"Effect {effect.id} is frozen after ambiguous provider response "
                f"({effect.error_code}). Human reconciliation required."
            ),
        )

    effect.state = "failed_safe_retry"
    effect.error_code = result.error_code or result.outcome
    effect.error_detail = (result.error_detail or "Provider declined dispatch.")[:500]
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="system",
        actor_id=result.provider_name,
        action="outbound.dispatch_failed",
        resource_type="outbound_effect",
        resource_id=str(effect.id),
        policy_result="denied",
        delta={"outcome": result.outcome, "error_code": effect.error_code},
        correlation_id=correlation_id,
    )
    db.commit()
    if result.outcome == "REJECTED":
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="OUTBOUND_PAYLOAD_REJECTED",
            title="Outbound provider rejected payload",
            detail=effect.error_detail or "Payload rejected before acceptance.",
        )
    raise AppProblemError(
        status_code=status.HTTP_502_BAD_GATEWAY,
        code="OUTBOUND_PROVIDER_UNAVAILABLE",
        title="Outbound provider unavailable before acceptance",
        detail=effect.error_detail or "Provider unavailable before accepting message.",
    )


def list_quote_outbound_effects(
    db: Session,
    *,
    ctx: TenantContext,
    quote_id: uuid.UUID,
) -> OutboundEffectListOut:
    """List outbound dispatch effects for a tenant quote."""
    rows = list(
        db.scalars(
            select(OutboundEffect)
            .where(
                OutboundEffect.tenant_id == ctx.tenant_id,
                OutboundEffect.quote_id == quote_id,
            )
            .order_by(OutboundEffect.created_at.desc())
        ).all()
    )
    return OutboundEffectListOut(
        items=[_serialize_effect(item) for item in rows],
        total=len(rows),
    )


def reconcile_outbound_effect(
    db: Session,
    *,
    ctx: TenantContext,
    effect_id: uuid.UUID,
    payload: OutboundEffectReconcileIn,
    correlation_id: str | None = None,
) -> OutboundEffectOut:
    """Resolve an UNKNOWN_EFFECT frozen outbound record via MFA human reconciliation."""
    # Locked so "sent" and "not sent" cannot both be accepted; "not sent" allows sending again.
    effect = db.scalar(
        select(OutboundEffect)
        .where(OutboundEffect.tenant_id == ctx.tenant_id, OutboundEffect.id == effect_id)
        .with_for_update()
    )
    if effect is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="OUTBOUND_EFFECT_NOT_FOUND",
            title="Outbound effect not found",
            detail="No outbound effect record exists in this tenant with that identifier.",
        )
    if effect.state != "unknown_effect_frozen":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="OUTBOUND_NOT_FROZEN",
            title="Outbound effect is not frozen",
            detail=f"Effect in state '{effect.state}' cannot be reconciled.",
        )
    if effect.version != payload.expected_version:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="STALE_VERSION",
            title="Stale outbound effect version",
            detail="Reload outbound effect before submitting reconciliation.",
        )

    now = datetime.now(tz=UTC)
    if payload.outcome == "confirmed_sent":
        effect.state = "reconciled_sent"
        if payload.provider_event_id:
            effect.provider_event_id = payload.provider_event_id.strip()[:160]
    else:
        effect.state = "reconciled_void"

    effect.reconciled_by_user_id = ctx.user.id
    effect.reconciliation_note = payload.reason.strip()
    effect.reconciled_at = now
    effect.updated_at = now
    effect.version += 1

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="outbound.reconciled",
        resource_type="outbound_effect",
        resource_id=str(effect.id),
        policy_result="allowed",
        delta={
            "outcome": payload.outcome,
            "new_state": effect.state,
            "provider_event_id": effect.provider_event_id,
        },
        correlation_id=correlation_id,
    )
    db.commit()
    db.refresh(effect)
    return _serialize_effect(effect)
