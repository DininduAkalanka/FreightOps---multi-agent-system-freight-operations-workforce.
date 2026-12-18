"""Deterministic Decimal invoice reconciliation variance service (FR-27, TC-26)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.dependencies import TenantContext
from app.core.config import Settings
from app.core.errors import AppProblemError, FieldErrorDetail
from app.documents.models import Document, StoredObject
from app.exceptions.models import ExceptionRecord
from app.finance.models import InvoiceReconciliation
from app.finance.schemas import (
    InvoiceLineVarianceOut,
    InvoiceReconciliationAckIn,
    InvoiceReconciliationCreateIn,
    InvoiceReconciliationListOut,
    InvoiceReconciliationOut,
)
from app.quotations.models import Quote, QuoteLine, QuoteRevision
from app.quotations.pricing import format_money, quantize_money


def _assert_finance_enabled(settings: Settings) -> None:
    if not settings.enable_invoice_reconciliation:
        raise AppProblemError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="FEATURE_DISABLED",
            title="Invoice reconciliation disabled",
            detail="P2 Invoice Reconciliation is disabled by configuration.",
        )


def _parse_decimal(raw: str, *, field_name: str, allow_negative: bool = False) -> Decimal:
    try:
        val = Decimal(raw.strip())
    except InvalidOperation as exc:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVALID_MONETARY_AMOUNT",
            title="Invalid monetary decimal",
            detail=f"Field '{field_name}' must be a valid finite Decimal value.",
            errors=[FieldErrorDetail(field=field_name, reason="invalid_decimal")],
        ) from exc
    if not val.is_finite():
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVALID_MONETARY_AMOUNT",
            title="Non-finite monetary value",
            detail=f"Field '{field_name}' must be finite.",
            errors=[FieldErrorDetail(field=field_name, reason="non_finite")],
        )
    if not allow_negative and val < Decimal("0"):
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVALID_MONETARY_AMOUNT",
            title="Negative monetary value forbidden",
            detail=f"Field '{field_name}' cannot be negative.",
            errors=[FieldErrorDetail(field=field_name, reason="negative")],
        )
    return val


def _serialize_reconciliation(row: InvoiceReconciliation) -> InvoiceReconciliationOut:
    q_ccy = row.quote_currency
    inv_ccy = row.invoice_currency
    return InvoiceReconciliationOut(
        id=row.id,
        tenant_id=row.tenant_id,
        quote_id=row.quote_id,
        quote_revision_id=row.quote_revision_id,
        document_id=row.document_id,
        exception_id=row.exception_id,
        invoice_number=row.invoice_number,
        vendor_name=row.vendor_name,
        quote_currency=q_ccy,
        invoice_currency=inv_ccy,
        approved_quote_total=format_money(Decimal(str(row.approved_quote_total)), q_ccy),
        invoice_total=format_money(Decimal(str(row.invoice_total)), inv_ccy),
        variance_amount=format_money(Decimal(str(row.variance_amount)), q_ccy),
        variance_percent=(
            f"{Decimal(str(row.variance_percent)).quantize(Decimal('0.01'))}"
            if row.variance_percent is not None
            else None
        ),
        tolerance_amount=format_money(Decimal(str(row.tolerance_amount)), q_ccy),
        status=row.status,
        line_mappings=[InvoiceLineVarianceOut(**item) for item in (row.line_mappings_json or [])],
        payment_authorized=False,
        payment_action_permitted=False,
        created_by_user_id=row.created_by_user_id,
        reviewed_by_user_id=row.reviewed_by_user_id,
        review_note=row.review_note,
        reviewed_at=row.reviewed_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        version=row.version,
    )


def reconcile_invoice_against_quote(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
    payload: InvoiceReconciliationCreateIn,
    correlation_id: str | None = None,
) -> InvoiceReconciliationOut:
    """Compare vendor invoice charges deterministically against approved quote revision."""
    _assert_finance_enabled(settings)

    quote = db.scalar(
        select(Quote).where(
            Quote.tenant_id == ctx.tenant_id,
            Quote.id == payload.quote_id,
        )
    )
    if quote is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="QUOTE_NOT_FOUND",
            title="Quote not found",
            detail="No quote exists in this tenant with that identifier.",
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
            title="Approved quotation required",
            detail="Invoice reconciliation is only permitted against an approved quote revision.",
        )

    if payload.document_id is not None:
        doc = db.scalar(
            select(Document).where(
                Document.tenant_id == ctx.tenant_id,
                Document.id == payload.document_id,
            )
        )
        if doc is None:
            raise AppProblemError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="DOCUMENT_NOT_FOUND",
                title="Document not found",
                detail="Referenced invoice document does not exist in this tenant.",
            )
        stored_obj = db.scalar(
            select(StoredObject).where(
                StoredObject.tenant_id == ctx.tenant_id,
                StoredObject.id == doc.object_id,
            )
        )
        if stored_obj is None or stored_obj.scan_state != "clean" or doc.parse_status == "blocked":
            raise AppProblemError(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="QUARANTINE_DOCUMENT_BLOCKED",
                title="Document failed quarantine scan",
                detail="Only clean, quarantine-passed documents can back invoice reconciliation.",
            )

    quote_ccy = rev.currency.upper()
    inv_ccy = payload.invoice_currency.strip().upper()
    inv_total = quantize_money(
        _parse_decimal(payload.invoice_total, field_name="invoice_total"), inv_ccy
    )
    tolerance = quantize_money(
        _parse_decimal(payload.tolerance_amount, field_name="tolerance_amount"), quote_ccy
    )
    approved_total = quantize_money(Decimal(str(rev.total)), quote_ccy)

    invoice_by_code: dict[str, Decimal] = {}
    invoice_lines_sum = Decimal("0")
    for idx, line in enumerate(payload.invoice_lines):
        code = line.charge_code.strip().upper()
        amt = quantize_money(
            _parse_decimal(
                line.amount,
                field_name=f"invoice_lines[{idx}].amount",
                allow_negative=True,
            ),
            inv_ccy,
        )
        invoice_by_code[code] = invoice_by_code.get(code, Decimal("0")) + amt
        invoice_lines_sum += amt

    if quantize_money(invoice_lines_sum, inv_ccy) != inv_total:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVOICE_TOTAL_MISMATCH",
            title="Invoice lines do not match invoice header total",
            detail=(
                f"Sum of invoice lines ({format_money(invoice_lines_sum, inv_ccy)}) does not equal "
                f"invoice_total ({format_money(inv_total, inv_ccy)})."
            ),
        )

    quote_lines = list(
        db.scalars(
            select(QuoteLine)
            .where(QuoteLine.tenant_id == ctx.tenant_id, QuoteLine.quote_revision_id == rev.id)
            .order_by(QuoteLine.line_order.asc())
        ).all()
    )
    quote_by_code: dict[str, Decimal] = {}
    for ql in quote_lines:
        qcode = ql.charge_code.strip().upper()
        quote_by_code[qcode] = quote_by_code.get(qcode, Decimal("0")) + quantize_money(
            Decimal(str(ql.amount)), quote_ccy
        )

    rec_id = uuid.uuid4()
    line_mappings: list[dict[str, str]] = []
    has_unmatched = False
    all_codes = list(dict.fromkeys([*quote_by_code.keys(), *invoice_by_code.keys()]))
    for code in all_codes:
        q_amt = quantize_money(quote_by_code.get(code, Decimal("0")), quote_ccy)
        i_amt = quantize_money(invoice_by_code.get(code, Decimal("0")), inv_ccy)
        diff = quantize_money(i_amt - q_amt, quote_ccy)
        if code not in quote_by_code:
            has_unmatched = True
            m_status = "unmatched_invoice_charge"
        elif code not in invoice_by_code:
            has_unmatched = True
            m_status = "missing_quote_charge"
        elif diff > Decimal("0"):
            m_status = "overbilled"
        elif diff < Decimal("0"):
            m_status = "underbilled"
        else:
            m_status = "matched"
        line_mappings.append(
            {
                "charge_code": code,
                "quote_amount": format_money(q_amt, quote_ccy),
                "invoice_amount": format_money(i_amt, inv_ccy),
                "variance_amount": format_money(diff, quote_ccy),
                "match_status": m_status,
            }
        )

    exception_id: uuid.UUID | None = None
    if inv_ccy != quote_ccy:
        rec_status = "currency_mismatch_blocked"
        variance_amt = quantize_money(Decimal("0"), quote_ccy)
        variance_pct: Decimal | None = None
        exc = ExceptionRecord(
            tenant_id=ctx.tenant_id,
            id=uuid.uuid4(),
            linked_type="invoice_reconciliation",
            linked_id=rec_id,
            kind="invoice_currency_mismatch",
            severity="high",
            state="open",
            summary=(
                f"Invoice {payload.invoice_number} currency {inv_ccy} mismatches "
                f"approved quote currency {quote_ccy}."
            ),
            evidence_json={
                "invoice_number": payload.invoice_number,
                "quote_currency": quote_ccy,
                "invoice_currency": inv_ccy,
            },
            history_json=[
                {
                    "action": "opened",
                    "at": datetime.now(tz=UTC).isoformat(),
                    "actor_id": str(ctx.user.id),
                }
            ],
        )
        db.add(exc)
        db.flush()
        exception_id = exc.id
    else:
        variance_amt = quantize_money(inv_total - approved_total, quote_ccy)
        variance_pct = (
            ((variance_amt / approved_total) * Decimal("100")).quantize(Decimal("0.0001"))
            if approved_total > Decimal("0")
            else None
        )
        abs_var = abs(variance_amt)
        if abs_var > tolerance or has_unmatched:
            rec_status = (
                "unmatched_lines_blocked"
                if (has_unmatched and abs_var <= tolerance)
                else "variance_flagged"
            )
            exc = ExceptionRecord(
                tenant_id=ctx.tenant_id,
                id=uuid.uuid4(),
                linked_type="invoice_reconciliation",
                linked_id=rec_id,
                kind="invoice_variance",
                severity="high" if abs_var > tolerance else "medium",
                state="open",
                summary=(
                    f"Invoice {payload.invoice_number} ({payload.vendor_name}) variance "
                    f"{format_money(variance_amt, quote_ccy)} {quote_ccy} vs approved "
                    f"{format_money(approved_total, quote_ccy)} {quote_ccy}."
                ),
                evidence_json={
                    "invoice_number": payload.invoice_number,
                    "approved_quote_total": format_money(approved_total, quote_ccy),
                    "invoice_total": format_money(inv_total, inv_ccy),
                    "variance_amount": format_money(variance_amt, quote_ccy),
                    "line_mappings": line_mappings,
                },
                history_json=[
                    {
                        "action": "opened",
                        "at": datetime.now(tz=UTC).isoformat(),
                        "actor_id": str(ctx.user.id),
                    }
                ],
            )
            db.add(exc)
            db.flush()
            exception_id = exc.id
        else:
            rec_status = "matched_within_tolerance"

    record = InvoiceReconciliation(
        tenant_id=ctx.tenant_id,
        id=rec_id,
        quote_id=quote.id,
        quote_revision_id=rev.id,
        document_id=payload.document_id,
        exception_id=exception_id,
        invoice_number=payload.invoice_number.strip(),
        vendor_name=payload.vendor_name.strip(),
        quote_currency=quote_ccy,
        invoice_currency=inv_ccy,
        approved_quote_total=approved_total,
        invoice_total=inv_total,
        variance_amount=variance_amt,
        variance_percent=variance_pct,
        tolerance_amount=tolerance,
        status=rec_status,
        line_mappings_json=line_mappings,
        payment_authorized=False,
        created_by_user_id=ctx.user.id,
    )
    db.add(record)
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="finance.invoice_reconciled",
        resource_type="invoice_reconciliation",
        resource_id=str(record.id),
        policy_result="allowed",
        delta={
            "quote_id": str(quote.id),
            "status": rec_status,
            "variance_amount": format_money(variance_amt, quote_ccy),
            "payment_authorized": False,
        },
        correlation_id=correlation_id,
    )
    db.commit()
    db.refresh(record)
    return _serialize_reconciliation(record)


def get_invoice_reconciliation(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
    reconciliation_id: uuid.UUID,
) -> InvoiceReconciliationOut:
    """Return one tenant invoice check as it is now (used to answer a retried create)."""
    _assert_finance_enabled(settings)
    row = db.scalar(
        select(InvoiceReconciliation).where(
            InvoiceReconciliation.tenant_id == ctx.tenant_id,
            InvoiceReconciliation.id == reconciliation_id,
        )
    )
    if row is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="RECONCILIATION_NOT_FOUND",
            title="Invoice check not found",
            detail="Requested invoice check does not exist in this tenant.",
        )
    return _serialize_reconciliation(row)


def list_invoice_reconciliations(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
) -> InvoiceReconciliationListOut:
    """List tenant invoice variance records."""
    _assert_finance_enabled(settings)
    rows = list(
        db.scalars(
            select(InvoiceReconciliation)
            .where(InvoiceReconciliation.tenant_id == ctx.tenant_id)
            .order_by(InvoiceReconciliation.created_at.desc())
        ).all()
    )
    return InvoiceReconciliationListOut(
        items=[_serialize_reconciliation(r) for r in rows],
        total=len(rows),
    )


def acknowledge_invoice_reconciliation(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
    reconciliation_id: uuid.UUID,
    payload: InvoiceReconciliationAckIn,
    correlation_id: str | None = None,
) -> InvoiceReconciliationOut:
    """Record MFA finance review note without ever authorizing outbound payment."""
    _assert_finance_enabled(settings)
    # Locked so two notes cannot both pass the version check.
    rec = db.scalar(
        select(InvoiceReconciliation)
        .where(
            InvoiceReconciliation.tenant_id == ctx.tenant_id,
            InvoiceReconciliation.id == reconciliation_id,
        )
        .with_for_update()
    )
    if rec is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="RECONCILIATION_NOT_FOUND",
            title="Reconciliation record not found",
            detail="No invoice reconciliation exists in this tenant with that ID.",
        )
    if rec.version != payload.expected_version:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="STALE_VERSION",
            title="Stale reconciliation version",
            detail="Reload invoice reconciliation record before submitting review note.",
        )

    now = datetime.now(tz=UTC)
    rec.status = "acknowledged_no_payment"
    rec.reviewed_by_user_id = ctx.user.id
    rec.review_note = payload.review_note.strip()
    rec.reviewed_at = now
    rec.updated_at = now
    rec.version += 1

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="finance.variance_acknowledged",
        resource_type="invoice_reconciliation",
        resource_id=str(rec.id),
        policy_result="allowed",
        delta={"status": rec.status, "payment_authorized": False},
        correlation_id=correlation_id,
    )
    db.commit()
    db.refresh(rec)
    return _serialize_reconciliation(rec)
