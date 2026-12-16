"""Inquiry extraction, manual fallback, immutable revisioning, and confirmation services."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from fastapi import status
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.dependencies import TenantContext
from app.core.config import Settings
from app.core.errors import AppProblemError
from app.core.pagination import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    CursorPage,
    decode_cursor,
    encode_cursor,
)
from app.core.telemetry import telemetry_registry
from app.inbox.models import Email
from app.inquiries.gateway import (
    PROMPT_ID,
    PROMPT_VERSION,
    ModelGatewayPort,
    build_model_gateway,
)
from app.inquiries.models import ExtractionRun, FieldEvidence, Inquiry, InquiryRevision
from app.inquiries.schemas import (
    EmailClassification,
    FieldEvidenceOut,
    InquiryConfirmIn,
    InquiryCorrectionIn,
    InquiryDetailOut,
    InquiryRevisionOut,
    InquirySummaryOut,
    ManualInquiryCreateIn,
)
from app.inquiries.verifier import VerifiedProposalResult, verify_and_sanitize_proposal
from app.usage.service import reserve_usage_event

_EDITABLE_REVISION_FIELDS = (
    "mode",
    "origin_code",
    "origin_namespace",
    "destination_code",
    "destination_namespace",
    "commodity",
    "package_count",
    "package_type",
    "gross_weight",
    "weight_unit",
    "volume",
    "volume_unit",
    "dimensions_text",
    "incoterm",
    "readiness_date",
)


def _lock_email_and_find_inquiry(
    db: Session, *, tenant_id: uuid.UUID, email_id: uuid.UUID
) -> uuid.UUID | None:
    """Lock the email row, then return the inquiry already made from it, if any.

    Manual entry and extraction both take this lock before creating an inquiry for an email,
    so they run one after the other; the second one sees the first one's inquiry. The unique
    index ``uq_inquiries_tenant_email`` is the backstop for any other writer.
    """
    db.execute(
        select(Email.id)
        .where(Email.tenant_id == tenant_id, Email.id == email_id)
        .with_for_update()
    )
    return db.scalar(
        select(Inquiry.id).where(Inquiry.tenant_id == tenant_id, Inquiry.email_id == email_id)
    )


def compute_missing_critical_fields(rev: InquiryRevision) -> list[str]:
    """Identify missing required RFQ fields using explicit null checks."""
    missing: list[str] = []
    if not rev.mode:
        missing.append("mode")
    # Same rule as the pricing gate: a route needs its location type and a weight needs its unit.
    if not rev.origin_code or not rev.origin_namespace:
        missing.append("origin")
    if not rev.destination_code or not rev.destination_namespace:
        missing.append("destination")
    if rev.gross_weight is None or not rev.weight_unit:
        missing.append("gross_weight")
    return missing


def _format_decimal(value: Decimal | None) -> str | None:
    """Format Decimal consistently across SQLite and PostgreSQL NUMERIC(16, 4)."""
    if value is None:
        return None
    normalized = value.normalize()
    _, _, exponent = normalized.as_tuple()
    if isinstance(exponent, int) and exponent > 0:
        normalized = normalized.quantize(Decimal(1))
    return format(normalized, "f")


def _serialize_revision(
    rev: InquiryRevision,
    evidence_rows: list[FieldEvidence],
) -> InquiryRevisionOut:
    return InquiryRevisionOut(
        id=rev.id,
        revision=rev.revision,
        source_kind=rev.source_kind,
        mode=rev.mode,
        origin_code=rev.origin_code,
        origin_namespace=rev.origin_namespace,
        destination_code=rev.destination_code,
        destination_namespace=rev.destination_namespace,
        commodity=rev.commodity,
        package_count=rev.package_count,
        package_type=rev.package_type,
        gross_weight=_format_decimal(rev.gross_weight),
        weight_unit=rev.weight_unit,
        volume=_format_decimal(rev.volume),
        volume_unit=rev.volume_unit,
        dimensions_text=rev.dimensions_text,
        incoterm=rev.incoterm,
        readiness_date=rev.readiness_date,
        correction_reason=rev.correction_reason,
        source_metadata=dict(rev.source_metadata or {}),
        created_by_user_id=rev.created_by_user_id,
        confirmed_by_user_id=rev.confirmed_by_user_id,
        confirmed_at=rev.confirmed_at,
        created_at=rev.created_at,
        evidence=[
            FieldEvidenceOut(
                id=ev.id,
                source_type=ev.source_type,
                source_id=ev.source_id,
                field_path=ev.field_path,
                start_offset=ev.start_offset,
                end_offset=ev.end_offset,
                page_number=ev.page_number,
                raw_text=ev.raw_text,
                normalized_value=ev.normalized_value,
                review_status=ev.review_status,
                created_at=ev.created_at,
            )
            for ev in evidence_rows
        ],
    )


def _load_inquiry_or_404(
    db: Session, *, tenant_id: uuid.UUID, inquiry_id: uuid.UUID, for_update: bool = False
) -> Inquiry:
    """Load an inquiry; changes lock it first, so the version they check cannot change."""
    stmt = select(Inquiry).where(Inquiry.tenant_id == tenant_id, Inquiry.id == inquiry_id)
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    inquiry = db.scalar(stmt)
    if inquiry is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="INQUIRY_NOT_FOUND",
            title="Inquiry not found",
            detail="No inquiry exists for the active tenant with that identifier.",
        )
    return inquiry


def get_inquiry_detail(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    inquiry_id: uuid.UUID,
) -> InquiryDetailOut:
    """Return inquiry detail alongside source email text, revisions, and verified evidence."""
    inquiry = _load_inquiry_or_404(db, tenant_id=tenant_id, inquiry_id=inquiry_id)

    revisions = list(
        db.scalars(
            select(InquiryRevision)
            .where(
                InquiryRevision.tenant_id == tenant_id,
                InquiryRevision.inquiry_id == inquiry.id,
            )
            .order_by(InquiryRevision.revision.asc())
        ).all()
    )
    rev_ids = [r.id for r in revisions]
    evidence_by_rev: dict[uuid.UUID, list[FieldEvidence]] = {rid: [] for rid in rev_ids}
    if rev_ids:
        all_ev = list(
            db.scalars(
                select(FieldEvidence)
                .where(
                    FieldEvidence.tenant_id == tenant_id,
                    FieldEvidence.inquiry_revision_id.in_(rev_ids),
                )
                .order_by(FieldEvidence.created_at.asc(), FieldEvidence.id.asc())
            ).all()
        )
        for ev in all_ev:
            evidence_by_rev.setdefault(ev.inquiry_revision_id, []).append(ev)

    email_obj: Email | None = None
    if inquiry.email_id is not None:
        email_obj = db.scalar(
            select(Email).where(Email.tenant_id == tenant_id, Email.id == inquiry.email_id)
        )

    latest_rev = revisions[-1] if revisions else None
    missing = compute_missing_critical_fields(latest_rev) if latest_rev else []

    return InquiryDetailOut(
        id=inquiry.id,
        email_id=inquiry.email_id,
        source_subject=email_obj.subject if email_obj else None,
        source_sender=email_obj.sender if email_obj else None,
        source_text=email_obj.sanitized_text_preview if email_obj else None,
        status=inquiry.status,
        current_revision=inquiry.current_revision,
        classification=inquiry.classification,
        classification_reason=inquiry.classification_reason,
        review_required=inquiry.review_required,
        warnings=list(inquiry.warnings or []),
        missing_fields=missing,
        version=inquiry.version,
        created_at=inquiry.created_at,
        updated_at=inquiry.updated_at,
        revisions=[_serialize_revision(r, evidence_by_rev.get(r.id, [])) for r in revisions],
    )


def list_inquiries(
    db: Session,
    *,
    ctx: TenantContext,
    settings: Settings,
    status_filter: str | None = None,
    cursor: str | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
) -> CursorPage[InquirySummaryOut]:
    """List inquiries for the active tenant using signed cursor pagination."""
    page_size = max(1, min(limit, MAX_PAGE_LIMIT))
    route = "inquiries:list"
    filter_fp = status_filter or ""

    stmt = select(Inquiry).where(Inquiry.tenant_id == ctx.tenant_id)
    if status_filter:
        stmt = stmt.where(Inquiry.status == status_filter)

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
                Inquiry.created_at < last_dt,
                and_(Inquiry.created_at == last_dt, Inquiry.id < last_id),
            )
        )

    stmt = stmt.order_by(Inquiry.created_at.desc(), Inquiry.id.desc()).limit(page_size + 1)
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
            InquirySummaryOut(
                id=row.id,
                email_id=row.email_id,
                status=row.status,
                current_revision=row.current_revision,
                classification=row.classification,
                classification_reason=row.classification_reason,
                review_required=row.review_required,
                warnings=list(row.warnings or []),
                version=row.version,
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
            for row in items
        ],
        next_cursor=next_cursor,
        has_more=has_more,
    )


def extract_inquiry_from_email(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    email_id: uuid.UUID,
    settings: Settings,
    gateway: ModelGatewayPort | None = None,
    actor_user_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
    commit: bool = True,
) -> InquiryDetailOut:
    """Run bounded Inquiry agent + deterministic verifier or manual fallback on kill-switch."""
    email = db.scalar(select(Email).where(Email.tenant_id == tenant_id, Email.id == email_id))
    if email is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="INQUIRY_EMAIL_NOT_FOUND",
            title="Source email not found",
            detail="No source email exists in the active tenant.",
        )

    if email.scan_state == "blocked":
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="EMAIL_SCAN_BLOCKED",
            title="Email blocked by quarantine scan",
            detail="Extraction is forbidden on blocked or malware-flagged emails.",
        )

    existing = db.scalar(
        select(Inquiry).where(Inquiry.tenant_id == tenant_id, Inquiry.email_id == email.id)
    )
    if existing is not None:
        return get_inquiry_detail(db, tenant_id=tenant_id, inquiry_id=existing.id)

    actor_kind = "user" if actor_user_id else "system"
    actor_id_str = str(actor_user_id) if actor_user_id else "worker-m3"

    # Manual fallback when AI kill-switch is enabled or gateway disabled (ai-security.md)
    if settings.ai_kill_switch_enabled or settings.model_gateway_mode == "disabled":
        existing_id = _lock_email_and_find_inquiry(db, tenant_id=tenant_id, email_id=email.id)
        if existing_id is not None:
            return get_inquiry_detail(db, tenant_id=tenant_id, inquiry_id=existing_id)
        run = ExtractionRun(
            tenant_id=tenant_id,
            subject_type="email",
            subject_id=email.id,
            prompt_id=PROMPT_ID,
            prompt_version=PROMPT_VERSION,
            model_provider="disabled",
            model_id="manual-fallback",
            status="kill_switched",
            input_tokens=0,
            output_tokens=0,
            latency_ms=0,
            warnings=["AI_KILL_SWITCH_ENABLED"],
        )
        db.add(run)
        db.flush()

        inquiry = Inquiry(
            tenant_id=tenant_id,
            email_id=email.id,
            status="needs_review",
            current_revision=1,
            classification=EmailClassification.UNKNOWN.value,
            classification_reason=(
                "Manual review required (AI extraction disabled via kill-switch)."
            ),
            review_required=True,
            warnings=["AI_KILL_SWITCH_ENABLED"],
            version=1,
        )
        db.add(inquiry)
        db.flush()

        rev = InquiryRevision(
            tenant_id=tenant_id,
            inquiry_id=inquiry.id,
            revision=1,
            source_kind="manual_fallback",
            source_metadata={
                "kill_switch": True,
                "gateway_mode": settings.model_gateway_mode,
                "extraction_run_id": str(run.id),
            },
            created_by_user_id=actor_user_id,
        )
        db.add(rev)
        email.classification = EmailClassification.UNKNOWN.value
        record_audit_event(
            db,
            tenant_id=tenant_id,
            actor_kind=actor_kind,
            actor_id=actor_id_str,
            action="inquiry.manual_fallback_created",
            resource_type="inquiry",
            resource_id=str(inquiry.id),
            policy_result="allowed",
            delta={"email_id": str(email.id), "reason": "ai_kill_switch_or_disabled"},
            correlation_id=correlation_id,
        )
        if commit:
            db.commit()
        else:
            db.flush()
        return get_inquiry_detail(db, tenant_id=tenant_id, inquiry_id=inquiry.id)

    # Meter usage deduplicated by email ID and enforce tenant AI quota (FR-23, TC-22).
    reserve_usage_event(
        db,
        tenant_id=tenant_id,
        source_event_id=f"email:{email.id}",
        metric="ai_extraction",
        amount=1,
        correlation_id=correlation_id,
    )

    active_gateway: ModelGatewayPort = gateway or build_model_gateway(settings)
    body_text = email.sanitized_text_preview or ""
    verified: VerifiedProposalResult | None = None
    last_invocation = None
    schema_error_detail: str | None = None

    # Bounded invocation with at most 1 repair attempt (agent-specification.md)
    for attempt in range(2):
        repair_fb = (
            schema_error_detail
            if attempt == 1
            else (
                verified.repair_feedback
                if (verified and verified.repair_needed and attempt == 1)
                else None
            )
        )
        gw_started = time.perf_counter()
        try:
            invocation = active_gateway.classify_and_extract_inquiry(
                email_id=email.id,
                subject=email.subject,
                body_text=body_text,
                repair_feedback=repair_fb,
            )
        finally:
            telemetry_registry.observe_model_gateway(
                provider=settings.model_gateway_mode,
                duration_seconds=time.perf_counter() - gw_started,
            )
        last_invocation = invocation
        try:
            verified = verify_and_sanitize_proposal(
                invocation.raw_payload,
                email_id=email.id,
                subject=email.subject,
                body_text=body_text,
            )
            schema_error_detail = None
            if not verified.repair_needed:
                break
        except ValueError as exc:
            schema_error_detail = str(exc)
            verified = None

    # Someone may have entered this email by hand while the model ran: keep their inquiry.
    existing_id = _lock_email_and_find_inquiry(db, tenant_id=tenant_id, email_id=email.id)
    if existing_id is not None:
        record_audit_event(
            db,
            tenant_id=tenant_id,
            actor_kind=actor_kind,
            actor_id=actor_id_str,
            action="inquiry.extraction_discarded",
            resource_type="inquiry",
            resource_id=str(existing_id),
            policy_result="allowed",
            delta={"email_id": str(email.id), "reason": "inquiry_already_exists"},
            correlation_id=correlation_id,
        )
        if commit:
            db.commit()
        else:
            db.flush()
        return get_inquiry_detail(db, tenant_id=tenant_id, inquiry_id=existing_id)

    if verified is None or last_invocation is None:
        prompt_id = last_invocation.prompt_id if last_invocation else PROMPT_ID
        prompt_ver = last_invocation.prompt_version if last_invocation else PROMPT_VERSION
        provider = last_invocation.model_provider if last_invocation else "unknown"
        model_id = last_invocation.model_id if last_invocation else "unknown"
        in_tok = last_invocation.input_tokens if last_invocation else 0
        out_tok = last_invocation.output_tokens if last_invocation else 0
        lat_ms = last_invocation.latency_ms if last_invocation else 0
        failed_run = ExtractionRun(
            tenant_id=tenant_id,
            subject_type="email",
            subject_id=email.id,
            prompt_id=prompt_id,
            prompt_version=prompt_ver,
            model_provider=provider,
            model_id=model_id,
            status="failed",
            input_tokens=in_tok,
            output_tokens=out_tok,
            latency_ms=lat_ms,
            warnings=["SCHEMA_VALIDATION_FAILED"],
        )
        db.add(failed_run)
        db.flush()

        inquiry = Inquiry(
            tenant_id=tenant_id,
            email_id=email.id,
            status="failed",
            current_revision=1,
            classification=EmailClassification.UNKNOWN.value,
            classification_reason=(
                "Extraction failed strict schema verification; manual entry required."
            ),
            review_required=True,
            warnings=["SCHEMA_VALIDATION_FAILED"],
            version=1,
        )
        db.add(inquiry)
        db.flush()

        rev = InquiryRevision(
            tenant_id=tenant_id,
            inquiry_id=inquiry.id,
            revision=1,
            source_kind="manual_fallback",
            source_metadata={
                "extraction_run_id": str(failed_run.id),
                "error": "SCHEMA_VALIDATION_FAILED",
            },
            created_by_user_id=actor_user_id,
        )
        db.add(rev)
        email.classification = EmailClassification.UNKNOWN.value
        record_audit_event(
            db,
            tenant_id=tenant_id,
            actor_kind=actor_kind,
            actor_id=actor_id_str,
            action="inquiry.extraction_failed",
            resource_type="inquiry",
            resource_id=str(inquiry.id),
            policy_result="flagged",
            delta={"email_id": str(email.id), "warning": "SCHEMA_VALIDATION_FAILED"},
            correlation_id=correlation_id,
        )
        if commit:
            db.commit()
        else:
            db.flush()
        return get_inquiry_detail(db, tenant_id=tenant_id, inquiry_id=inquiry.id)

    run = ExtractionRun(
        tenant_id=tenant_id,
        subject_type="email",
        subject_id=email.id,
        prompt_id=last_invocation.prompt_id,
        prompt_version=last_invocation.prompt_version,
        model_provider=last_invocation.model_provider,
        model_id=last_invocation.model_id,
        status="succeeded",
        input_tokens=last_invocation.input_tokens,
        output_tokens=last_invocation.output_tokens,
        latency_ms=last_invocation.latency_ms,
        warnings=list(verified.warnings),
    )
    db.add(run)
    db.flush()

    proposal = verified.proposal
    f = proposal.fields

    inquiry = Inquiry(
        tenant_id=tenant_id,
        email_id=email.id,
        status="needs_review",
        current_revision=1,
        classification=proposal.classification.value,
        classification_reason=proposal.classification_reason[:500],
        review_required=True,
        warnings=list(verified.warnings),
        version=1,
    )
    db.add(inquiry)
    db.flush()

    parsed_readiness: date | None = (
        date.fromisoformat(str(f.readiness_date.value))
        if f.readiness_date.value is not None
        else None
    )

    rev = InquiryRevision(
        tenant_id=tenant_id,
        inquiry_id=inquiry.id,
        revision=1,
        source_kind="ai_extracted",
        mode=str(f.mode.value) if f.mode.value is not None else None,
        origin_code=str(f.origin.value) if f.origin.value is not None else None,
        origin_namespace=f.origin.namespace,
        destination_code=str(f.destination.value) if f.destination.value is not None else None,
        destination_namespace=f.destination.namespace,
        commodity=str(f.commodity.value) if f.commodity.value is not None else None,
        package_count=int(f.package_count.value) if f.package_count.value is not None else None,
        package_type=str(f.package_type.value) if f.package_type.value is not None else None,
        gross_weight=(
            Decimal(str(f.gross_weight.value)) if f.gross_weight.value is not None else None
        ),
        weight_unit=f.gross_weight.unit,
        volume=Decimal(str(f.volume.value)) if f.volume.value is not None else None,
        volume_unit=f.volume.unit,
        dimensions_text=(
            str(f.dimensions_text.value) if f.dimensions_text.value is not None else None
        ),
        incoterm=str(f.incoterm.value) if f.incoterm.value is not None else None,
        readiness_date=parsed_readiness,
        source_metadata={
            "extraction_run_id": str(run.id),
            "prompt_id": last_invocation.prompt_id,
            "prompt_version": last_invocation.prompt_version,
            "prompt_hash": last_invocation.prompt_hash,
            "model_provider": last_invocation.model_provider,
            "model_id": last_invocation.model_id,
        },
        created_by_user_id=actor_user_id,
    )
    db.add(rev)
    db.flush()

    for ev in verified.verified_evidence:
        db.add(
            FieldEvidence(
                tenant_id=tenant_id,
                inquiry_revision_id=rev.id,
                source_type=ev.source_type,
                source_id=ev.source_id,
                field_path=ev.field_path,
                start_offset=ev.start_offset,
                end_offset=ev.end_offset,
                page_number=ev.page_number,
                raw_text=ev.raw_text[:500],
                normalized_value=ev.normalized_value[:500] if ev.normalized_value else None,
                extraction_run_id=run.id,
                review_status=ev.review_status,
            )
        )

    email.classification = proposal.classification.value

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_kind=actor_kind,
        actor_id=actor_id_str,
        action="inquiry.extracted",
        resource_type="inquiry",
        resource_id=str(inquiry.id),
        policy_result="allowed",
        delta={
            "email_id": str(email.id),
            "classification": proposal.classification.value,
            "warnings": verified.warnings,
        },
        correlation_id=correlation_id,
    )

    if verified.prompt_injection_detected:
        record_audit_event(
            db,
            tenant_id=tenant_id,
            actor_kind=actor_kind,
            actor_id=actor_id_str,
            action="ai.prompt_injection_flagged",
            resource_type="email",
            resource_id=str(email.id),
            policy_result="flagged",
            delta={"inquiry_id": str(inquiry.id), "warnings": verified.warnings},
            correlation_id=correlation_id,
        )

    if commit:
        db.commit()
    else:
        db.flush()
    return get_inquiry_detail(db, tenant_id=tenant_id, inquiry_id=inquiry.id)


def create_manual_inquiry(
    db: Session,
    *,
    ctx: TenantContext,
    payload: ManualInquiryCreateIn,
    correlation_id: str | None = None,
) -> InquiryDetailOut:
    """Create a manual inquiry directly when operator initiates or overrides extraction."""
    if payload.email_id is not None:
        # Lock the email so two concurrent manual entries cannot both pass the check below.
        email = db.scalar(
            select(Email)
            .where(Email.tenant_id == ctx.tenant_id, Email.id == payload.email_id)
            .with_for_update()
        )
        if email is None:
            raise AppProblemError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="INQUIRY_EMAIL_NOT_FOUND",
                title="Email not found",
                detail="Linked source email does not exist in this tenant.",
            )
        # Same guards as extraction: never link a blocked email, never two inquiries per email.
        if email.scan_state == "blocked":
            raise AppProblemError(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="EMAIL_SCAN_BLOCKED",
                title="Email blocked by quarantine scan",
                detail="An inquiry cannot be linked to a blocked or malware-flagged email.",
            )
        existing = db.scalar(
            select(Inquiry.id).where(
                Inquiry.tenant_id == ctx.tenant_id, Inquiry.email_id == email.id
            )
        )
        if existing is not None:
            raise AppProblemError(
                status_code=status.HTTP_409_CONFLICT,
                code="INQUIRY_EXISTS_FOR_EMAIL",
                title="Email already has an inquiry",
                detail=f"Email already has inquiry {existing}; correct that inquiry instead.",
            )
        email.classification = payload.classification.value

    inquiry = Inquiry(
        tenant_id=ctx.tenant_id,
        email_id=payload.email_id,
        status="needs_review",
        current_revision=1,
        classification=payload.classification.value,
        classification_reason=payload.classification_reason,
        review_required=True,
        warnings=[],
        version=1,
    )
    db.add(inquiry)
    try:
        db.flush()
    except IntegrityError as exc:
        # Backstop: another writer created an inquiry for this email first.
        db.rollback()
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="INQUIRY_EXISTS_FOR_EMAIL",
            title="Email already has an inquiry",
            detail="Email already has an inquiry; correct that inquiry instead.",
        ) from exc

    rev = InquiryRevision(
        tenant_id=ctx.tenant_id,
        inquiry_id=inquiry.id,
        revision=1,
        source_kind="manual_fallback",
        mode=payload.mode,
        origin_code=payload.origin_code,
        origin_namespace=payload.origin_namespace,
        destination_code=payload.destination_code,
        destination_namespace=payload.destination_namespace,
        commodity=payload.commodity,
        package_count=payload.package_count,
        package_type=payload.package_type,
        gross_weight=payload.gross_weight,
        weight_unit=payload.weight_unit,
        volume=payload.volume,
        volume_unit=payload.volume_unit,
        dimensions_text=payload.dimensions_text,
        incoterm=payload.incoterm,
        readiness_date=payload.readiness_date,
        correction_reason="Manual inquiry entry",
        source_metadata={"entry_mode": "manual"},
        created_by_user_id=ctx.user.id,
    )
    db.add(rev)

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="inquiry.manual_created",
        resource_type="inquiry",
        resource_id=str(inquiry.id),
        policy_result="allowed",
        delta={"classification": payload.classification.value},
        correlation_id=correlation_id,
    )
    db.commit()
    return get_inquiry_detail(db, tenant_id=ctx.tenant_id, inquiry_id=inquiry.id)


def correct_inquiry(
    db: Session,
    *,
    ctx: TenantContext,
    inquiry_id: uuid.UUID,
    payload: InquiryCorrectionIn,
    if_match_version: int | None = None,
    correlation_id: str | None = None,
) -> InquiryDetailOut:
    """Create immutable human-corrected revision preserving prior history and evidence."""
    inquiry = _load_inquiry_or_404(
        db, tenant_id=ctx.tenant_id, inquiry_id=inquiry_id, for_update=True
    )

    expected_ver = (
        payload.expected_version if payload.expected_version is not None else if_match_version
    )
    if expected_ver is None:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="EXPECTED_VERSION_REQUIRED",
            title="Expected version required",
            detail="Provide expected_version or If-Match header to prevent stale overwrites.",
        )
    if (
        payload.expected_version is not None
        and if_match_version is not None
        and payload.expected_version != if_match_version
    ):
        raise AppProblemError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="VERSION_HEADER_MISMATCH",
            title="Conflicting version headers",
            detail="If-Match header does not match body expected_version.",
        )

    if inquiry.version != expected_ver:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="INQUIRY_VERSION_CONFLICT",
            title="Stale inquiry version",
            detail=f"Expected version {expected_ver}, current version is {inquiry.version}.",
        )

    latest = db.scalar(
        select(InquiryRevision).where(
            InquiryRevision.tenant_id == ctx.tenant_id,
            InquiryRevision.inquiry_id == inquiry.id,
            InquiryRevision.revision == inquiry.current_revision,
        )
    )
    if latest is None:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="INQUIRY_REVISION_MISSING",
            title="Missing base revision",
            detail="Current revision snapshot could not be found.",
        )

    new_values: dict[str, Any] = {
        field: getattr(latest, field) for field in _EDITABLE_REVISION_FIELDS
    }
    changed_fields: list[str] = []
    for field in _EDITABLE_REVISION_FIELDS:
        if field in payload.model_fields_set:
            val = getattr(payload, field)
            if val != new_values[field]:
                changed_fields.append(field)
            new_values[field] = val

    if (
        payload.classification is not None
        and payload.classification.value != inquiry.classification
    ):
        inquiry.classification = payload.classification.value
        changed_fields.append("classification")
        if inquiry.email_id is not None:
            email_obj = db.scalar(
                select(Email).where(Email.tenant_id == ctx.tenant_id, Email.id == inquiry.email_id)
            )
            if email_obj is not None:
                email_obj.classification = inquiry.classification

    if payload.classification_reason is not None:
        inquiry.classification_reason = payload.classification_reason

    new_rev = InquiryRevision(
        tenant_id=ctx.tenant_id,
        inquiry_id=inquiry.id,
        revision=latest.revision + 1,
        source_kind="human_corrected",
        correction_reason=payload.correction_reason,
        source_metadata={
            "base_revision": latest.revision,
            "edited_fields": changed_fields,
        },
        created_by_user_id=ctx.user.id,
        **new_values,
    )
    db.add(new_rev)
    db.flush()

    inquiry.current_revision = new_rev.revision
    inquiry.status = "needs_review"
    inquiry.review_required = True
    inquiry.version += 1
    inquiry.updated_at = datetime.now(tz=UTC)

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="inquiry.corrected",
        resource_type="inquiry",
        resource_id=str(inquiry.id),
        policy_result="allowed",
        delta={
            "from_revision": latest.revision,
            "to_revision": new_rev.revision,
            "edited_fields": changed_fields,
            "correction_reason": payload.correction_reason,
        },
        correlation_id=correlation_id,
    )
    db.commit()
    return get_inquiry_detail(db, tenant_id=ctx.tenant_id, inquiry_id=inquiry.id)


def confirm_inquiry(
    db: Session,
    *,
    ctx: TenantContext,
    inquiry_id: uuid.UUID,
    payload: InquiryConfirmIn,
    correlation_id: str | None = None,
) -> InquiryDetailOut:
    """Confirm an exact inquiry revision for downstream quotation drafting (FR-08)."""
    inquiry = _load_inquiry_or_404(
        db, tenant_id=ctx.tenant_id, inquiry_id=inquiry_id, for_update=True
    )

    if inquiry.version != payload.expected_version:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="INQUIRY_VERSION_CONFLICT",
            title="Stale inquiry version",
            detail=(
                f"Expected version {payload.expected_version}, "
                f"current version is {inquiry.version}."
            ),
        )
    if inquiry.current_revision != payload.revision:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="INQUIRY_REVISION_MISMATCH",
            title="Revision mismatch",
            detail=(
                f"Confirmation must target current revision {inquiry.current_revision}, "
                f"received {payload.revision}."
            ),
        )

    rev = db.scalar(
        select(InquiryRevision).where(
            InquiryRevision.tenant_id == ctx.tenant_id,
            InquiryRevision.inquiry_id == inquiry.id,
            InquiryRevision.revision == payload.revision,
        )
    )
    if rev is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="INQUIRY_REVISION_NOT_FOUND",
            title="Inquiry revision not found",
            detail="Requested revision does not exist.",
        )

    now = datetime.now(tz=UTC)
    rev.confirmed_by_user_id = ctx.user.id
    rev.confirmed_at = now

    missing = compute_missing_critical_fields(rev)
    inquiry.status = "clarification" if missing else "confirmed"
    inquiry.review_required = bool(missing)
    inquiry.version += 1
    inquiry.updated_at = now

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="inquiry.confirmed",
        resource_type="inquiry",
        resource_id=str(inquiry.id),
        policy_result="allowed",
        delta={
            "revision": rev.revision,
            "status": inquiry.status,
            "missing_fields": missing,
        },
        correlation_id=correlation_id,
    )
    db.commit()
    return get_inquiry_detail(db, tenant_id=ctx.tenant_id, inquiry_id=inquiry.id)
