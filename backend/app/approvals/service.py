"""Approval workflow state transitions, separation of duties, and export gate (M5)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.approvals.models import Approval
from app.approvals.schemas import ApprovalDecisionIn, ApprovalOut, QuoteExportOut, QuoteSubmitIn
from app.audit.service import record_audit_event
from app.auth.dependencies import TenantContext
from app.core.config import Settings
from app.core.errors import AppProblemError, FieldErrorDetail
from app.core.pagination import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    CursorPage,
    decode_cursor,
    encode_cursor,
)
from app.organizations.models import Membership
from app.quotations.models import Quote, QuoteLine, QuoteRevision
from app.quotations.pricing import format_money
from app.quotations.schemas import QuoteLineOut


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _serialize_approval(app_row: Approval) -> ApprovalOut:
    return ApprovalOut(
        id=app_row.id,
        action_type=app_row.action_type,
        quote_id=app_row.quote_id,
        quote_revision_id=app_row.quote_revision_id,
        revision_num=app_row.revision_num,
        payload_hash=app_row.payload_hash,
        requested_by_user_id=app_row.requested_by_user_id,
        reviewer_id=app_row.reviewer_id,
        decision=app_row.decision,
        reason=app_row.reason,
        expires_at=app_row.expires_at,
        decided_at=app_row.decided_at,
        created_at=app_row.created_at,
        version=app_row.version,
    )


def submit_quote_for_approval(
    db: Session,
    *,
    ctx: TenantContext,
    quote_id: uuid.UUID,
    payload: QuoteSubmitIn,
    correlation_id: str | None = None,
) -> ApprovalOut:
    """Submit exact current firm quote revision for independent human review (FR-15)."""
    quote = db.scalar(select(Quote).where(Quote.tenant_id == ctx.tenant_id, Quote.id == quote_id))
    if quote is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="QUOTE_NOT_FOUND",
            title="Quote not found",
            detail="No quote exists in the active tenant with that identifier.",
        )

    if quote.version != payload.expected_version:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="QUOTE_VERSION_CONFLICT",
            title="Stale quote version",
            detail=(
                f"Expected version {payload.expected_version}, "
                f"current version is {quote.version}."
            ),
        )

    if quote.current_revision != payload.revision:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="QUOTE_REVISION_MISMATCH",
            title="Stale quote revision",
            detail=(
                f"Must submit current revision {quote.current_revision}, "
                f"got {payload.revision}."
            ),
        )

    rev = db.scalar(
        select(QuoteRevision).where(
            QuoteRevision.tenant_id == ctx.tenant_id,
            QuoteRevision.quote_id == quote.id,
            QuoteRevision.revision == payload.revision,
        )
    )
    if rev is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="QUOTE_REVISION_NOT_FOUND",
            title="Quote revision not found",
            detail="Target quote revision does not exist.",
        )

    if rev.status == "clarification":
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="CLARIFICATION_CANNOT_BE_SUBMITTED",
            title="Clarification draft cannot enter commercial approval",
            detail=(
                "Resolve missing inputs and calculate a firm quotation revision "
                "before submitting."
            ),
            errors=[FieldErrorDetail(field="status", reason="clarification")],
        )
    if rev.status != "draft":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="QUOTE_NOT_SUBMITTABLE",
            title="Quote revision cannot be submitted",
            detail=f"Quote revision in status '{rev.status}' cannot be submitted.",
        )

    if (
        payload.expected_payload_hash is not None
        and payload.expected_payload_hash != rev.payload_hash
    ):
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="PAYLOAD_HASH_MISMATCH",
            title="Payload hash mismatch",
            detail="Submitted payload hash does not match immutable revision hash.",
        )

    now = datetime.now(tz=UTC)
    if _as_utc(rev.expires_at) <= now:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="QUOTE_EXPIRED",
            title="Quote revision expired",
            detail="Recalculate quote with active rates before submitting for approval.",
            errors=[FieldErrorDetail(field="expires_at", reason="expired")],
        )

    # Supersede any lingering pending approvals cleanly before creating the new pending task.
    old_pending = list(
        db.scalars(
            select(Approval).where(
                Approval.tenant_id == ctx.tenant_id,
                Approval.quote_id == quote.id,
                Approval.decision == "pending",
            )
        ).all()
    )
    for item in old_pending:
        item.decision = "superseded"
        item.reason = "Superseded by newer submission"
        item.decided_at = now
        item.version += 1

    approval = Approval(
        tenant_id=ctx.tenant_id,
        action_type="quote_approval",
        quote_id=quote.id,
        quote_revision_id=rev.id,
        revision_num=rev.revision,
        payload_hash=rev.payload_hash,
        requested_by_user_id=ctx.user.id,
        decision="pending",
        expires_at=rev.expires_at,
        version=1,
    )
    db.add(approval)
    rev.status = "submitted"
    quote.status = "pending_approval"
    quote.version += 1
    quote.updated_at = now
    db.flush()

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="quote.submitted",
        resource_type="quote",
        resource_id=str(quote.id),
        policy_result="allowed",
        delta={
            "approval_id": str(approval.id),
            "revision": rev.revision,
            "payload_hash": rev.payload_hash,
        },
        correlation_id=correlation_id,
    )
    db.commit()
    return _serialize_approval(approval)


def list_approvals(
    db: Session,
    *,
    ctx: TenantContext,
    settings: Settings,
    decision_filter: str | None = None,
    cursor: str | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
) -> CursorPage[ApprovalOut]:
    """Cursor-paginated review queue scoped to active tenant."""
    page_size = max(1, min(limit, MAX_PAGE_LIMIT))
    route = "approvals:list"
    filter_fp = decision_filter or ""

    stmt = select(Approval).where(Approval.tenant_id == ctx.tenant_id)
    if decision_filter:
        stmt = stmt.where(Approval.decision == decision_filter)

    if cursor:
        last_dt, last_id = decode_cursor(
            cursor,
            secret=settings.secret_key.get_secret_value(),
            expected_tenant_id=ctx.tenant_id,
            expected_route=route,
            expected_filter_fingerprint=filter_fp,
        )
        stmt = stmt.where(
            or_(
                Approval.created_at < last_dt,
                and_(Approval.created_at == last_dt, Approval.id < last_id),
            )
        )

    stmt = stmt.order_by(Approval.created_at.desc(), Approval.id.desc()).limit(page_size + 1)
    rows = list(db.scalars(stmt).all())
    has_more = len(rows) > page_size
    items = rows[:page_size]

    next_cursor: str | None = None
    if has_more and items:
        tail = items[-1]
        next_cursor = encode_cursor(
            secret=settings.secret_key.get_secret_value(),
            tenant_id=ctx.tenant_id,
            route=route,
            created_at=tail.created_at,
            item_id=tail.id,
            filter_fingerprint=filter_fp,
        )

    return CursorPage(
        items=[_serialize_approval(r) for r in items],
        next_cursor=next_cursor,
        has_more=has_more,
    )


def get_approval_detail(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    approval_id: uuid.UUID,
) -> ApprovalOut:
    """Return single tenant-scoped approval item."""
    row = db.scalar(
        select(Approval).where(Approval.tenant_id == tenant_id, Approval.id == approval_id)
    )
    if row is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="APPROVAL_NOT_FOUND",
            title="Approval not found",
            detail="No approval record exists in the active tenant with that identifier.",
        )
    return _serialize_approval(row)


def decide_approval(
    db: Session,
    *,
    ctx: TenantContext,
    approval_id: uuid.UUID,
    payload: ApprovalDecisionIn,
    correlation_id: str | None = None,
) -> ApprovalOut:
    """Record distinct human reviewer approve/reject bound to exact payload hash (TC-14)."""
    approval = db.scalar(
        select(Approval).where(Approval.tenant_id == ctx.tenant_id, Approval.id == approval_id)
    )
    if approval is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="APPROVAL_NOT_FOUND",
            title="Approval not found",
            detail="No approval record exists in the active tenant with that identifier.",
        )

    quote = db.scalar(
        select(Quote).where(Quote.tenant_id == ctx.tenant_id, Quote.id == approval.quote_id)
    )
    rev = db.scalar(
        select(QuoteRevision).where(
            QuoteRevision.tenant_id == ctx.tenant_id,
            QuoteRevision.id == approval.quote_revision_id,
        )
    )
    if quote is None or rev is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="QUOTE_NOT_FOUND",
            title="Linked quote not found",
            detail="Quote or revision linked to this approval does not exist.",
        )

    # 1. Distinct reviewer separation of duties (BR-06, SEC-08)
    prohibited_reviewers = {
        quote.created_by_user_id,
        approval.requested_by_user_id,
        rev.created_by_user_id,
    }
    if ctx.user.id in prohibited_reviewers:
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="user",
            actor_id=str(ctx.user.id),
            action="approval.self_decision_denied",
            resource_type="approval",
            resource_id=str(approval.id),
            policy_result="denied",
            delta={"reason": "self_approval_forbidden", "quote_id": str(quote.id)},
            correlation_id=correlation_id,
        )
        db.commit()
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="SELF_APPROVAL_FORBIDDEN",
            title="Self-approval is forbidden",
            detail="Reviewer must be an authorized user distinct from quote creator and submitter.",
        )

    # 2. Must still be pending & matching version
    if approval.decision != "pending":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="APPROVAL_ALREADY_DECIDED",
            title="Approval is immutable",
            detail=f"Approval is already in terminal state '{approval.decision}'.",
        )
    if approval.version != payload.expected_version:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="APPROVAL_VERSION_CONFLICT",
            title="Stale approval version",
            detail=(
                f"Expected version {payload.expected_version}, "
                f"current version is {approval.version}."
            ),
        )

    # 3. Verify quote revision & payload hash exact match (rejects modified payload)
    if (
        quote.current_revision != approval.revision_num
        or rev.payload_hash != approval.payload_hash
        or payload.expected_payload_hash != approval.payload_hash
    ):
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="PAYLOAD_HASH_MISMATCH",
            title="Revision or payload hash mismatch",
            detail="Quote revision or payload hash changed after submission.",
        )

    # 4. Enforce non-expired validity
    now = datetime.now(tz=UTC)
    if _as_utc(rev.expires_at) <= now or _as_utc(approval.expires_at) <= now:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="QUOTE_EXPIRED",
            title="Submitted quote expired",
            detail="Cannot approve an expired quotation revision.",
            errors=[FieldErrorDetail(field="expires_at", reason="expired")],
        )

    approval.decision = payload.decision
    approval.reviewer_id = ctx.user.id
    approval.reason = payload.reason
    approval.decided_at = now
    approval.version += 1

    if payload.decision == "approved":
        rev.status = "approved"
        quote.status = "approved"
    else:
        rev.status = "rejected"
        quote.status = "draft"

    quote.version += 1
    quote.updated_at = now

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action=f"approval.{payload.decision}",
        resource_type="approval",
        resource_id=str(approval.id),
        policy_result="allowed",
        delta={
            "quote_id": str(quote.id),
            "revision": approval.revision_num,
            "payload_hash": approval.payload_hash,
            "reason": payload.reason,
        },
        correlation_id=correlation_id,
    )
    db.commit()
    return _serialize_approval(approval)


def export_approved_quote(
    db: Session,
    *,
    ctx: TenantContext,
    quote_id: uuid.UUID,
    now_override: datetime | None = None,
    correlation_id: str | None = None,
) -> QuoteExportOut:
    """Export current approved, non-expired quote revision after full server recheck (TC-15)."""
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
            title="Approved current revision required for export",
            detail="Only the current human-approved quote revision may be exported.",
            errors=[FieldErrorDetail(field="status", reason="not_approved")],
        )

    approval = db.scalar(
        select(Approval)
        .where(
            Approval.tenant_id == ctx.tenant_id,
            Approval.quote_id == quote.id,
            Approval.quote_revision_id == rev.id,
            Approval.decision == "approved",
            Approval.payload_hash == rev.payload_hash,
        )
        .order_by(Approval.decided_at.desc())
    )
    if approval is None or approval.reviewer_id is None or approval.decided_at is None:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="APPROVAL_RECORD_MISSING",
            title="Matching approval record not found",
            detail="No immutable approval matching the current payload hash exists.",
        )

    # Re-verify reviewer still holds an active membership in this tenant (TC-14 / TC-15)
    reviewer_membership = db.scalar(
        select(Membership).where(
            Membership.tenant_id == ctx.tenant_id,
            Membership.user_id == approval.reviewer_id,
            Membership.status == "active",
        )
    )
    if reviewer_membership is None:
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="APPROVER_MEMBERSHIP_REVOKED",
            title="Approver membership no longer active",
            detail="Approving reviewer's tenant membership was revoked; re-approval required.",
        )

    now = now_override or datetime.now(tz=UTC)
    if _as_utc(rev.expires_at) <= now or _as_utc(approval.expires_at) <= now:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="APPROVAL_EXPIRED",
            title="Approved quotation has expired",
            detail="Quotation validity expired; recalculate and re-approve before exporting.",
            errors=[FieldErrorDetail(field="expires_at", reason="expired")],
        )

    lines = list(
        db.scalars(
            select(QuoteLine)
            .where(QuoteLine.tenant_id == ctx.tenant_id, QuoteLine.quote_revision_id == rev.id)
            .order_by(QuoteLine.line_order.asc())
        ).all()
    )

    line_out = [
        QuoteLineOut(
            id=ln.id,
            line_order=ln.line_order,
            charge_code=ln.charge_code,
            description=ln.description,
            basis=ln.basis,
            quantity=str(Decimal(str(ln.quantity)).normalize()),
            unit_price=format_money(Decimal(str(ln.unit_price)), ln.currency),
            amount=format_money(Decimal(str(ln.amount)), ln.currency),
            currency=ln.currency,
            source_rate_row_id=ln.source_rate_row_id,
        )
        for ln in lines
    ]

    ccy = rev.currency
    sub_str = format_money(Decimal(str(rev.subtotal)), ccy)
    tot_str = format_money(Decimal(str(rev.total)), ccy)
    export_text = (
        f"APPROVED QUOTATION EXPORT (P0 MANUAL COPY/EXPORT ONLY)\n"
        f"Quote ID: {quote.id} | Revision: {rev.revision}\n"
        f"Payload Hash: {rev.payload_hash}\n"
        f"Approved By: {approval.reviewer_id} at {approval.decided_at.isoformat()}\n"
        f"Valid Until (UTC): {rev.expires_at.isoformat()}\n"
        f"{rev.draft_text}\n"
        f"Total: {tot_str} {ccy}"
    )

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="quote.exported",
        resource_type="quote",
        resource_id=str(quote.id),
        policy_result="allowed",
        delta={
            "revision": rev.revision,
            "payload_hash": rev.payload_hash,
            "approval_id": str(approval.id),
        },
        correlation_id=correlation_id,
    )
    db.commit()

    return QuoteExportOut(
        quote_id=quote.id,
        revision=rev.revision,
        status=rev.status,
        payload_hash=rev.payload_hash,
        approved_by_user_id=approval.reviewer_id,
        approved_at=approval.decided_at,
        expires_at=rev.expires_at,
        currency=ccy,
        subtotal=sub_str,
        total=tot_str,
        lines=line_out,
        export_text=export_text,
        outbound_send_enabled=False,
    )


def reject_outbound_send_in_p0(
    db: Session,
    *,
    ctx: TenantContext,
    quote_id: uuid.UUID,
    settings: Settings,
    correlation_id: str | None = None,
) -> None:
    """Explicitly reject outbound email/quote send in P0 baseline (TC-15, BR-09)."""
    _ = settings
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
        detail="External send integration is deferred to P1; use approved manual export.",
    )
