"""Quotation drafting, deterministic calculation, and immutable revisioning services (M4)."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.approvals.models import Approval
from app.audit.service import record_audit_event
from app.auth.dependencies import TenantContext
from app.core.config import Settings
from app.core.errors import AppProblemError, FieldErrorDetail
from app.core.idempotency import (
    hash_request_payload,
    lookup_idempotent_response,
    store_idempotent_response,
)
from app.core.pagination import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    CursorPage,
    decode_cursor,
    encode_cursor,
)
from app.inquiries.models import Inquiry, InquiryRevision
from app.quotations.models import Quote, QuoteLine, QuoteRevision
from app.quotations.pricing import (
    PricingBlockedError,
    calculate_deterministic_quote,
    format_money,
    quantize_money,
)
from app.quotations.schemas import (
    QuoteCreateIn,
    QuoteDetailOut,
    QuoteLineOut,
    QuoteRecalculateIn,
    QuoteRevisionOut,
    QuoteSummaryOut,
)
from app.rates.models import PricingRule, RateRow, RateVersion
from app.rates.service import independently_approved


def _fmt_qty(value: Decimal) -> str:
    normalized = value.normalize()
    _, _, exponent = normalized.as_tuple()
    if isinstance(exponent, int) and exponent > 0:
        normalized = normalized.quantize(Decimal(1))
    return format(normalized, "f")


def _serialize_quote_revision(
    rev: QuoteRevision,
    lines: list[QuoteLine],
) -> QuoteRevisionOut:
    ccy = rev.currency
    return QuoteRevisionOut(
        id=rev.id,
        revision=rev.revision,
        inquiry_revision=rev.inquiry_revision,
        rate_version_id=rev.rate_version_id,
        status=rev.status,
        input_snapshot=dict(rev.input_snapshot or {}),
        rule_version=rev.rule_version,
        currency=ccy,
        subtotal=format_money(Decimal(str(rev.subtotal)), ccy),
        total=format_money(Decimal(str(rev.total)), ccy),
        expires_at=rev.expires_at,
        payload_hash=rev.payload_hash,
        draft_text=rev.draft_text,
        created_by_user_id=rev.created_by_user_id,
        created_at=rev.created_at,
        lines=[
            QuoteLineOut(
                id=ln.id,
                line_order=ln.line_order,
                charge_code=ln.charge_code,
                description=ln.description,
                basis=ln.basis,
                quantity=_fmt_qty(Decimal(str(ln.quantity))),
                unit_price=format_money(Decimal(str(ln.unit_price)), ln.currency),
                amount=format_money(Decimal(str(ln.amount)), ln.currency),
                currency=ln.currency,
                source_rate_row_id=ln.source_rate_row_id,
            )
            for ln in lines
        ],
    )


def get_quote_detail(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    quote_id: uuid.UUID,
) -> QuoteDetailOut:
    """Load quote header plus all ordered revisions and itemized charge lines."""
    quote = db.scalar(select(Quote).where(Quote.tenant_id == tenant_id, Quote.id == quote_id))
    if quote is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="QUOTE_NOT_FOUND",
            title="Quote not found",
            detail="No quote exists in the active tenant with that identifier.",
        )

    revisions = list(
        db.scalars(
            select(QuoteRevision)
            .where(QuoteRevision.tenant_id == tenant_id, QuoteRevision.quote_id == quote.id)
            .order_by(QuoteRevision.revision.asc())
        ).all()
    )
    rev_ids = [r.id for r in revisions]
    lines_by_rev: dict[uuid.UUID, list[QuoteLine]] = {rid: [] for rid in rev_ids}
    if rev_ids:
        all_lines = list(
            db.scalars(
                select(QuoteLine)
                .where(QuoteLine.tenant_id == tenant_id, QuoteLine.quote_revision_id.in_(rev_ids))
                .order_by(QuoteLine.line_order.asc())
            ).all()
        )
        for ln in all_lines:
            lines_by_rev.setdefault(ln.quote_revision_id, []).append(ln)

    return QuoteDetailOut(
        id=quote.id,
        inquiry_id=quote.inquiry_id,
        status=quote.status,
        current_revision=quote.current_revision,
        created_by_user_id=quote.created_by_user_id,
        created_at=quote.created_at,
        updated_at=quote.updated_at,
        version=quote.version,
        revisions=[
            _serialize_quote_revision(r, lines_by_rev.get(r.id, [])) for r in revisions
        ],
    )


def list_quotes(
    db: Session,
    *,
    ctx: TenantContext,
    settings: Settings,
    status_filter: str | None = None,
    cursor: str | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
) -> CursorPage[QuoteSummaryOut]:
    """List tenant quotes using HMAC-signed cursor pagination."""
    page_size = max(1, min(limit, MAX_PAGE_LIMIT))
    route = "quotes:list"
    filter_fp = status_filter or ""

    stmt = select(Quote).where(Quote.tenant_id == ctx.tenant_id)
    if status_filter:
        stmt = stmt.where(Quote.status == status_filter)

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
                Quote.created_at < last_dt,
                and_(Quote.created_at == last_dt, Quote.id < last_id),
            )
        )

    stmt = stmt.order_by(Quote.created_at.desc(), Quote.id.desc()).limit(page_size + 1)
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
        items=[
            QuoteSummaryOut(
                id=row.id,
                inquiry_id=row.inquiry_id,
                status=row.status,
                current_revision=row.current_revision,
                created_by_user_id=row.created_by_user_id,
                created_at=row.created_at,
                updated_at=row.updated_at,
                version=row.version,
            )
            for row in items
        ],
        next_cursor=next_cursor,
        has_more=has_more,
    )


def _load_confirmed_inquiry_revision(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    inquiry_id: uuid.UUID,
    inquiry_revision_num: int,
) -> tuple[Inquiry, InquiryRevision]:
    inquiry = db.scalar(
        select(Inquiry).where(Inquiry.tenant_id == tenant_id, Inquiry.id == inquiry_id)
    )
    if inquiry is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="INQUIRY_NOT_FOUND",
            title="Inquiry not found",
            detail="No inquiry exists in the active tenant with that identifier.",
        )

    if inquiry.current_revision != inquiry_revision_num:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="INQUIRY_REVISION_MISMATCH",
            title="Inquiry revision mismatch",
            detail=(
                f"Expected current inquiry revision {inquiry.current_revision}, "
                f"got {inquiry_revision_num}."
            ),
        )

    inq_rev = db.scalar(
        select(InquiryRevision).where(
            InquiryRevision.tenant_id == tenant_id,
            InquiryRevision.inquiry_id == inquiry.id,
            InquiryRevision.revision == inquiry_revision_num,
        )
    )
    if inq_rev is None or inq_rev.confirmed_at is None:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INQUIRY_NOT_CONFIRMED",
            title="Confirmed inquiry required",
            detail="Confirm the inquiry revision before generating a firm quotation.",
            errors=[FieldErrorDetail(field="inquiry_revision", reason="not_confirmed")],
        )
    return inquiry, inq_rev


def _load_rate_and_rules(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    rate_version_id: uuid.UUID | None,
) -> tuple[RateVersion | None, list[RateRow], dict[str, PricingRule]]:
    rules = list(
        db.scalars(
            select(PricingRule)
            .where(PricingRule.tenant_id == tenant_id, independently_approved())
            # Newest last, so it wins where older data has several approved versions.
            .order_by(PricingRule.created_at, PricingRule.id)
        ).all()
    )
    rules_by_ref = {r.rule_ref: r for r in rules}
    if rate_version_id is None:
        return None, [], rules_by_ref

    rv = db.scalar(
        select(RateVersion).where(
            RateVersion.tenant_id == tenant_id,
            RateVersion.id == rate_version_id,
        )
    )
    if rv is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="RATE_VERSION_NOT_FOUND",
            title="Rate version not found",
            detail="No rate version exists in the active tenant with that identifier.",
        )
    rate_rows = list(
        db.scalars(
            select(RateRow).where(
                RateRow.tenant_id == tenant_id, RateRow.rate_version_id == rv.id
            )
        ).all()
    )
    return rv, rate_rows, rules_by_ref


def _build_clarification_revision_payload(
    *,
    inquiry_id: uuid.UUID,
    inq_rev: InquiryRevision,
    rate_version_id: uuid.UUID | None,
    currency: str,
    valid_days: int,
    blocked_code: str,
    blocked_detail: str,
    blocked_errors: list[FieldErrorDetail],
) -> tuple[dict[str, Any], str, str, datetime]:
    now = datetime.now(tz=UTC)
    expires_at = now + timedelta(days=valid_days)
    snapshot: dict[str, Any] = {
        "inquiry_revision": inq_rev.revision,
        "mode": inq_rev.mode,
        "origin_code": inq_rev.origin_code,
        "destination_code": inq_rev.destination_code,
        "blocked_code": blocked_code,
        "blocked_detail": blocked_detail,
        "missing_or_blocked_fields": [
            {"field": e.field, "reason": e.reason} for e in blocked_errors
        ],
    }
    issues = "; ".join(f"{e.field}: {e.reason}" for e in blocked_errors) or blocked_detail
    draft_text = (
        f"Clarification Draft | Inquiry {inquiry_id} (rev {inq_rev.revision})\n"
        f"Status: Firm quote blocked ({blocked_code})\n"
        f"Missing or unresolved items: {issues}\n"
        "No pricing figures are included until missing inputs or approved rates are provided."
    )
    canonical = json.dumps(
        {
            "inquiry_id": str(inquiry_id),
            "inquiry_revision": inq_rev.revision,
            "rate_version_id": str(rate_version_id) if rate_version_id else None,
            "blocked_code": blocked_code,
            "currency": currency.upper(),
            "total": format_money(Decimal("0"), currency),
            "expires_at": expires_at.isoformat(),
        },
        sort_keys=True,
    )
    payload_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return snapshot, draft_text, payload_hash, expires_at


def _compute_or_clarify(
    db: Session,
    *,
    ctx: TenantContext,
    inquiry_id: uuid.UUID,
    inq_rev: InquiryRevision,
    rate_version_id: uuid.UUID | None,
    rate_row_id: uuid.UUID | None,
    fx_rule_ref: str | None,
    service: str,
    currency: str,
    valid_days: int,
    allow_clarification_draft: bool,
) -> tuple[str, dict[str, Any], str, str, Decimal, Decimal, datetime, str, str, list[Any]]:
    rv, rate_rows, rules_by_ref = _load_rate_and_rules(
        db, tenant_id=ctx.tenant_id, rate_version_id=rate_version_id
    )
    ccy = currency.upper()
    if rv is None:
        blocked = PricingBlockedError(
            code="RATE_VERSION_REQUIRED",
            title="Rate version required for firm quotation",
            detail="Provide an approved RateVersion or request a clarification draft.",
            errors=[FieldErrorDetail(field="rate_version_id", reason="missing")],
        )
        if not allow_clarification_draft:
            raise AppProblemError(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code=blocked.code,
                title=blocked.title,
                detail=blocked.detail,
                errors=blocked.errors,
            )
        snap, draft, phash, exp = _build_clarification_revision_payload(
            inquiry_id=inquiry_id,
            inq_rev=inq_rev,
            rate_version_id=None,
            currency=ccy,
            valid_days=valid_days,
            blocked_code=blocked.code,
            blocked_detail=blocked.detail,
            blocked_errors=blocked.errors,
        )
        zero = quantize_money(Decimal("0"), ccy)
        return ("clarification", snap, "clarification-v1", ccy, zero, zero, exp, phash, draft, [])

    try:
        calc = calculate_deterministic_quote(
            inquiry_id=inquiry_id,
            inquiry_rev=inq_rev,
            rate_version=rv,
            rate_rows=rate_rows,
            rules_by_ref=rules_by_ref,
            service=service,
            target_currency=ccy,
            explicit_rate_row_id=rate_row_id,
            fx_rule_ref=fx_rule_ref,
            valid_days=valid_days,
        )
        return (
            "draft",
            calc.input_snapshot,
            calc.rule_version,
            calc.currency,
            calc.subtotal,
            calc.total,
            calc.expires_at,
            calc.payload_hash,
            calc.draft_text,
            calc.lines,
        )
    except PricingBlockedError as exc:
        if not allow_clarification_draft:
            raise AppProblemError(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code=exc.code,
                title=exc.title,
                detail=exc.detail,
                errors=exc.errors,
            ) from exc
        snap, draft, phash, exp = _build_clarification_revision_payload(
            inquiry_id=inquiry_id,
            inq_rev=inq_rev,
            rate_version_id=rv.id,
            currency=ccy,
            valid_days=valid_days,
            blocked_code=exc.code,
            blocked_detail=exc.detail,
            blocked_errors=exc.errors,
        )
        zero = quantize_money(Decimal("0"), ccy)
        return ("clarification", snap, "clarification-v1", ccy, zero, zero, exp, phash, draft, [])


def create_quote(
    db: Session,
    *,
    ctx: TenantContext,
    payload: QuoteCreateIn,
    idempotency_key: str | None = None,
    correlation_id: str | None = None,
) -> QuoteDetailOut:
    """Create a deterministic quote draft or factual clarification draft (FR-12..FR-14)."""
    route = "POST:/api/v1/quotes"
    req_hash = hash_request_payload(payload.model_dump(mode="json"))
    if idempotency_key:
        cached = lookup_idempotent_response(
            db,
            tenant_id=ctx.tenant_id,
            actor_id=ctx.user.id,
            route=route,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
        )
        if cached is not None:
            # Only the ID is kept for a key: return the quote as it is now.
            return get_quote_detail(
                db, tenant_id=ctx.tenant_id, quote_id=uuid.UUID(str(cached[1]["id"]))
            )

    _, inq_rev = _load_confirmed_inquiry_revision(
        db,
        tenant_id=ctx.tenant_id,
        inquiry_id=payload.inquiry_id,
        inquiry_revision_num=payload.inquiry_revision,
    )

    (
        rev_status,
        snapshot,
        rule_ver,
        ccy,
        subtotal,
        total,
        expires_at,
        payload_hash,
        draft_text,
        lines,
    ) = _compute_or_clarify(
        db,
        ctx=ctx,
        inquiry_id=payload.inquiry_id,
        inq_rev=inq_rev,
        rate_version_id=payload.rate_version_id,
        rate_row_id=payload.rate_row_id,
        fx_rule_ref=payload.fx_rule_ref,
        service=payload.service,
        currency=payload.currency,
        valid_days=payload.valid_days,
        allow_clarification_draft=payload.allow_clarification_draft,
    )

    quote = Quote(
        tenant_id=ctx.tenant_id,
        inquiry_id=payload.inquiry_id,
        status=rev_status,
        current_revision=1,
        created_by_user_id=ctx.user.id,
        version=1,
    )
    db.add(quote)
    db.flush()

    q_rev = QuoteRevision(
        tenant_id=ctx.tenant_id,
        quote_id=quote.id,
        revision=1,
        inquiry_revision=inq_rev.revision,
        rate_version_id=payload.rate_version_id,
        status=rev_status,
        input_snapshot=snapshot,
        rule_version=rule_ver,
        currency=ccy,
        subtotal=subtotal,
        total=total,
        expires_at=expires_at,
        payload_hash=payload_hash,
        draft_text=draft_text,
        created_by_user_id=ctx.user.id,
    )
    db.add(q_rev)
    db.flush()

    for ln in lines:
        db.add(
            QuoteLine(
                tenant_id=ctx.tenant_id,
                quote_revision_id=q_rev.id,
                line_order=ln.line_order,
                charge_code=ln.charge_code,
                description=ln.description,
                basis=ln.basis,
                quantity=ln.quantity,
                unit_price=ln.unit_price,
                amount=ln.amount,
                currency=ln.currency,
                source_rate_row_id=ln.source_rate_row_id,
            )
        )

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="quote.created" if rev_status == "draft" else "quote.clarification_created",
        resource_type="quote",
        resource_id=str(quote.id),
        policy_result="allowed",
        delta={
            "revision": 1,
            "currency": ccy,
            "total": format_money(total, ccy),
            "payload_hash": payload_hash,
        },
        correlation_id=correlation_id,
    )
    db.flush()
    detail = get_quote_detail(db, tenant_id=ctx.tenant_id, quote_id=quote.id)
    if idempotency_key:
        store_idempotent_response(
            db,
            tenant_id=ctx.tenant_id,
            actor_id=ctx.user.id,
            route=route,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
            response_status=status.HTTP_201_CREATED,
            response_body={"id": str(detail.id)},
        )
    db.commit()
    return detail


def recalculate_quote(
    db: Session,
    *,
    ctx: TenantContext,
    quote_id: uuid.UUID,
    payload: QuoteRecalculateIn,
    correlation_id: str | None = None,
) -> QuoteDetailOut:
    """Create a new immutable QuoteRevision with optimistic version concurrency."""
    # Locked so a submission, decision or recalculation cannot overlap on the same quote.
    quote = db.scalar(
        select(Quote)
        .where(Quote.tenant_id == ctx.tenant_id, Quote.id == quote_id)
        .with_for_update()
    )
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

    prev = db.scalar(
        select(QuoteRevision).where(
            QuoteRevision.tenant_id == ctx.tenant_id,
            QuoteRevision.quote_id == quote.id,
            QuoteRevision.revision == quote.current_revision,
        )
    )
    if prev is None:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="QUOTE_REVISION_MISSING",
            title="Missing base quote revision",
            detail="Prior quote revision could not be loaded.",
        )

    inq_rev_num = payload.inquiry_revision or prev.inquiry_revision
    _, inq_rev = _load_confirmed_inquiry_revision(
        db,
        tenant_id=ctx.tenant_id,
        inquiry_id=quote.inquiry_id,
        inquiry_revision_num=inq_rev_num,
    )

    target_rv_id = (
        payload.rate_version_id
        if payload.rate_version_id is not None
        else prev.rate_version_id
    )
    target_service = payload.service or str(prev.input_snapshot.get("service", "STANDARD"))
    target_currency = payload.currency or prev.currency

    (
        rev_status,
        snapshot,
        rule_ver,
        ccy,
        subtotal,
        total,
        expires_at,
        payload_hash,
        draft_text,
        lines,
    ) = _compute_or_clarify(
        db,
        ctx=ctx,
        inquiry_id=quote.inquiry_id,
        inq_rev=inq_rev,
        rate_version_id=target_rv_id,
        rate_row_id=payload.rate_row_id,
        fx_rule_ref=payload.fx_rule_ref,
        service=target_service,
        currency=target_currency,
        valid_days=payload.valid_days,
        allow_clarification_draft=payload.allow_clarification_draft,
    )

    new_rev_num = prev.revision + 1
    q_rev = QuoteRevision(
        tenant_id=ctx.tenant_id,
        quote_id=quote.id,
        revision=new_rev_num,
        inquiry_revision=inq_rev.revision,
        rate_version_id=target_rv_id,
        status=rev_status,
        input_snapshot=snapshot,
        rule_version=rule_ver,
        currency=ccy,
        subtotal=subtotal,
        total=total,
        expires_at=expires_at,
        payload_hash=payload_hash,
        draft_text=draft_text,
        created_by_user_id=ctx.user.id,
    )
    db.add(q_rev)
    db.flush()

    for ln in lines:
        db.add(
            QuoteLine(
                tenant_id=ctx.tenant_id,
                quote_revision_id=q_rev.id,
                line_order=ln.line_order,
                charge_code=ln.charge_code,
                description=ln.description,
                basis=ln.basis,
                quantity=ln.quantity,
                unit_price=ln.unit_price,
                amount=ln.amount,
                currency=ln.currency,
                source_rate_row_id=ln.source_rate_row_id,
            )
        )

    quote.current_revision = new_rev_num
    quote.status = rev_status
    quote.version += 1
    quote.updated_at = datetime.now(tz=UTC)

    # Edits/recalculation invalidate any pending approvals on prior revisions (FR-15, TC-14).
    pending_approvals = list(
        db.scalars(
            select(Approval).where(
                Approval.tenant_id == ctx.tenant_id,
                Approval.quote_id == quote.id,
                Approval.decision == "pending",
            )
        ).all()
    )
    now_sup = datetime.now(tz=UTC)
    for app_row in pending_approvals:
        app_row.decision = "superseded"
        app_row.reason = f"Superseded by quote revision {new_rev_num}"
        app_row.decided_at = now_sup
        app_row.version += 1

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="quote.recalculated",
        resource_type="quote",
        resource_id=str(quote.id),
        policy_result="allowed",
        delta={
            "from_revision": prev.revision,
            "to_revision": new_rev_num,
            "total": format_money(total, ccy),
            "payload_hash": payload_hash,
        },
        correlation_id=correlation_id,
    )
    db.commit()
    return get_quote_detail(db, tenant_id=ctx.tenant_id, quote_id=quote.id)
