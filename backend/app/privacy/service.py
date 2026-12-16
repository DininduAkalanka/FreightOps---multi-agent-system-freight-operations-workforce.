"""Privacy export, hold-guarded deletion, and restore tombstone reconciliation (FR-21, TC-20)."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.dependencies import TenantContext
from app.core.errors import AppProblemError, FieldErrorDetail
from app.customers.models import Customer
from app.documents.models import Document, DocumentExtraction
from app.exceptions.models import ExceptionRecord
from app.inbox.models import Email
from app.inquiries.models import Inquiry
from app.privacy.models import DeletionRequest, DeletionTombstone, PrivacyExport
from app.privacy.schemas import (
    DeletionRequestCreateIn,
    DeletionRequestExecuteIn,
    DeletionRequestOut,
    PrivacyExportCreateIn,
    PrivacyExportOut,
    TombstoneReconcileOut,
)
from app.quotations.models import Quote
from app.shipments.models import Shipment
from app.usage.models import UsageEvent


def _serialize_deletion(row: DeletionRequest) -> DeletionRequestOut:
    return DeletionRequestOut(
        id=row.id,
        subject_type=row.subject_type,
        subject_id=row.subject_id,
        legal_basis=row.legal_basis,
        legal_hold=row.legal_hold,
        hold_reason=row.hold_reason,
        status=row.status,
        requested_by_user_id=row.requested_by_user_id,
        approved_by_user_id=row.approved_by_user_id,
        executed_at=row.executed_at,
        created_at=row.created_at,
        version=row.version,
    )


def create_tenant_privacy_export(
    db: Session,
    *,
    ctx: TenantContext,
    payload: PrivacyExportCreateIn,
    correlation_id: str | None = None,
) -> PrivacyExportOut:
    """Export authorized tenant records exclusively, omitting secrets and raw credentials."""
    tid = ctx.tenant_id
    customers = list(db.scalars(select(Customer).where(Customer.tenant_id == tid)).all())
    emails = list(db.scalars(select(Email).where(Email.tenant_id == tid)).all())
    inquiries = list(db.scalars(select(Inquiry).where(Inquiry.tenant_id == tid)).all())
    quotes = list(db.scalars(select(Quote).where(Quote.tenant_id == tid)).all())
    shipments = list(db.scalars(select(Shipment).where(Shipment.tenant_id == tid)).all())
    exceptions = list(
        db.scalars(select(ExceptionRecord).where(ExceptionRecord.tenant_id == tid)).all()
    )
    usage_events = list(db.scalars(select(UsageEvent).where(UsageEvent.tenant_id == tid)).all())

    records: dict[str, list[dict[str, Any]]] = {
        "customers": [
            {
                "id": str(c.id),
                "name": c.name,
                "external_ref": c.external_ref,
                "contact_email": c.contact_email,
                "status": c.status,
            }
            for c in customers
        ],
        "emails": [
            {
                "id": str(e.id),
                "sender": e.sender,
                "subject": e.subject,
                "classification": e.classification,
                "scan_state": e.scan_state,
                "received_at": e.received_at.isoformat(),
            }
            for e in emails
        ],
        "inquiries": [
            {
                "id": str(i.id),
                "status": i.status,
                "classification": i.classification,
                "current_revision": i.current_revision,
            }
            for i in inquiries
        ],
        "quotes": [
            {
                "id": str(q.id),
                "inquiry_id": str(q.inquiry_id),
                "status": q.status,
                "current_revision": q.current_revision,
            }
            for q in quotes
        ],
        "shipments": [
            {
                "id": str(s.id),
                "external_ref": s.external_ref,
                "mode": s.mode,
                "origin_code": s.origin_code,
                "destination_code": s.destination_code,
                "status": s.status,
            }
            for s in shipments
        ],
        "exceptions": [
            {
                "id": str(ex.id),
                "kind": ex.kind,
                "state": ex.state,
                "summary": ex.summary,
            }
            for ex in exceptions
        ],
        "usage_events": [
            {
                "id": str(u.id),
                "metric": u.metric,
                "amount": u.amount,
                "period_ym": u.period_ym,
            }
            for u in usage_events
        ],
    }

    counts = {k: len(v) for k, v in records.items()}
    canonical = json.dumps(records, sort_keys=True)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    now = datetime.now(tz=UTC)
    expires_at = now + timedelta(days=payload.expires_in_days)

    exp_row = PrivacyExport(
        tenant_id=tid,
        requested_by_user_id=ctx.user.id,
        status="completed",
        record_counts_json=counts,
        bundle_sha256=digest,
        expires_at=expires_at,
    )
    db.add(exp_row)
    db.flush()

    record_audit_event(
        db,
        tenant_id=tid,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="privacy.export_created",
        resource_type="privacy_export",
        resource_id=str(exp_row.id),
        policy_result="allowed",
        delta={"record_counts": counts, "bundle_sha256": digest},
        correlation_id=correlation_id,
    )
    db.commit()

    return PrivacyExportOut(
        id=exp_row.id,
        status=exp_row.status,
        record_counts=counts,
        bundle_sha256=digest,
        expires_at=exp_row.expires_at,
        created_at=exp_row.created_at,
        records=records,
    )


def _verify_subject_exists_in_tenant(
    db: Session, *, tenant_id: uuid.UUID, subject_type: str, subject_id: uuid.UUID
) -> None:
    found: object | None = None
    if subject_type == "email":
        found = db.scalar(
            select(Email).where(Email.tenant_id == tenant_id, Email.id == subject_id)
        )
    elif subject_type == "customer":
        found = db.scalar(
            select(Customer).where(Customer.tenant_id == tenant_id, Customer.id == subject_id)
        )
    elif subject_type == "document":
        found = db.scalar(
            select(Document).where(Document.tenant_id == tenant_id, Document.id == subject_id)
        )
    if found is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="DELETION_SUBJECT_NOT_FOUND",
            title="Deletion subject not found",
            detail="No tenant record exists for the requested subject_type and subject_id.",
        )


def create_deletion_request(
    db: Session,
    *,
    ctx: TenantContext,
    payload: DeletionRequestCreateIn,
    correlation_id: str | None = None,
) -> DeletionRequestOut:
    """Create a deletion request, blocking execution when legal hold applies."""
    _verify_subject_exists_in_tenant(
        db,
        tenant_id=ctx.tenant_id,
        subject_type=payload.subject_type,
        subject_id=payload.subject_id,
    )

    initial_status = "blocked_legal_hold" if payload.legal_hold else "pending"
    row = DeletionRequest(
        tenant_id=ctx.tenant_id,
        subject_type=payload.subject_type,
        subject_id=payload.subject_id,
        legal_basis=payload.legal_basis,
        legal_hold=payload.legal_hold,
        hold_reason=payload.hold_reason,
        status=initial_status,
        requested_by_user_id=ctx.user.id,
        version=1,
    )
    db.add(row)
    db.flush()

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action=(
            "privacy.deletion_held" if payload.legal_hold else "privacy.deletion_requested"
        ),
        resource_type="deletion_request",
        resource_id=str(row.id),
        policy_result="denied" if payload.legal_hold else "allowed",
        delta={
            "subject_type": payload.subject_type,
            "subject_id": str(payload.subject_id),
            "legal_hold": payload.legal_hold,
        },
        correlation_id=correlation_id,
    )
    db.commit()
    return _serialize_deletion(row)


def _apply_tombstone_scrub(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    target_table: str,
    target_id: uuid.UUID,
) -> bool:
    """Deterministically scrub derived PII/text for a tombstoned target record."""
    changed = False
    if target_table == "emails":
        email = db.scalar(
            select(Email).where(Email.tenant_id == tenant_id, Email.id == target_id)
        )
        if email is not None and email.sanitized_text_preview != "[REDACTED_BY_DELETION_TOMBSTONE]":
            email.sanitized_text_preview = "[REDACTED_BY_DELETION_TOMBSTONE]"
            email.subject = "[REDACTED]"
            email.sender = "deleted@redacted.invalid"
            changed = True
    elif target_table == "customers":
        cust = db.scalar(
            select(Customer).where(Customer.tenant_id == tenant_id, Customer.id == target_id)
        )
        if cust is not None and cust.status != "deleted":
            cust.name = "[REDACTED]"
            cust.contact_email = "deleted@redacted.invalid"
            cust.contact_name = None
            cust.status = "deleted"
            changed = True
    elif target_table == "documents":
        doc = db.scalar(
            select(Document).where(Document.tenant_id == tenant_id, Document.id == target_id)
        )
        if doc is not None and doc.parse_status != "deleted":
            doc.parse_status = "deleted"
            doc.filename = "redacted"
            db.execute(
                delete(DocumentExtraction).where(
                    DocumentExtraction.tenant_id == tenant_id,
                    DocumentExtraction.document_id == target_id,
                )
            )
            changed = True
    return changed


def execute_deletion_request(
    db: Session,
    *,
    ctx: TenantContext,
    request_id: uuid.UUID,
    payload: DeletionRequestExecuteIn,
    correlation_id: str | None = None,
) -> DeletionRequestOut:
    """Execute deletion and persist immutable tombstone unless blocked by legal hold."""
    # Locked so the same request cannot run twice.
    row = db.scalar(
        select(DeletionRequest)
        .where(DeletionRequest.tenant_id == ctx.tenant_id, DeletionRequest.id == request_id)
        .with_for_update()
    )
    if row is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="DELETION_REQUEST_NOT_FOUND",
            title="Deletion request not found",
            detail="No deletion request exists in active tenant with that identifier.",
        )

    if row.legal_hold or row.status == "blocked_legal_hold":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="LEGAL_HOLD_ACTIVE",
            title="Legal hold blocks deletion",
            detail=row.hold_reason or "Active legal/retention hold prevents deletion.",
            errors=[FieldErrorDetail(field="legal_hold", reason="active")],
        )

    if row.version != payload.expected_version:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="DELETION_VERSION_CONFLICT",
            title="Stale deletion request version",
            detail=f"Expected version {payload.expected_version}, current is {row.version}.",
        )

    if row.status != "pending":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="DELETION_ALREADY_PROCESSED",
            title="Deletion already executed",
            detail=f"Cannot execute request in state '{row.status}'.",
        )

    table_map = {
        "email": "emails",
        "customer": "customers",
        "document": "documents",
    }
    target_table = table_map[row.subject_type]
    _apply_tombstone_scrub(
        db, tenant_id=ctx.tenant_id, target_table=target_table, target_id=row.subject_id
    )

    now = datetime.now(tz=UTC)
    t_hash = hashlib.sha256(
        f"{ctx.tenant_id}:{target_table}:{row.subject_id}".encode()
    ).hexdigest()
    db.add(
        DeletionTombstone(
            tenant_id=ctx.tenant_id,
            deletion_request_id=row.id,
            target_table=target_table,
            target_id=row.subject_id,
            tombstone_hash=t_hash,
            applied_at=now,
        )
    )

    row.status = "executed"
    row.approved_by_user_id = ctx.user.id
    row.executed_at = now
    row.version += 1

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="privacy.deletion_executed",
        resource_type="deletion_request",
        resource_id=str(row.id),
        policy_result="allowed",
        delta={
            "target_table": target_table,
            "target_id": str(row.subject_id),
            "tombstone_hash": t_hash,
        },
        correlation_id=correlation_id,
    )
    db.commit()
    return _serialize_deletion(row)


def reapply_deletion_tombstones(
    db: Session,
    *,
    ctx: TenantContext,
    correlation_id: str | None = None,
) -> TombstoneReconcileOut:
    """Re-apply all tenant deletion tombstones after backup restore reconciliation (TC-20/30)."""
    tombstones = list(
        db.scalars(
            select(DeletionTombstone).where(DeletionTombstone.tenant_id == ctx.tenant_id)
        ).all()
    )
    rescrubbed = 0
    for ts in tombstones:
        if _apply_tombstone_scrub(
            db,
            tenant_id=ctx.tenant_id,
            target_table=ts.target_table,
            target_id=ts.target_id,
        ):
            rescrubbed += 1

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="privacy.tombstones_reconciled",
        resource_type="tenant",
        resource_id=str(ctx.tenant_id),
        policy_result="allowed",
        delta={"tombstones_checked": len(tombstones), "records_rescrubbed": rescrubbed},
        correlation_id=correlation_id,
    )
    db.commit()
    return TombstoneReconcileOut(
        tombstones_checked=len(tombstones),
        records_rescrubbed=rescrubbed,
    )
