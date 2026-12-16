"""Quarantined document registration, scan completion, and tenant-scoped lookup (FR-05)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.dependencies import TenantContext
from app.core.config import Settings
from app.core.errors import AppProblemError
from app.core.logging import trace_id_ctx
from app.core.pagination import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    CursorPage,
    decode_cursor,
    encode_cursor,
)
from app.core.telemetry import telemetry_registry
from app.documents.models import Document, StoredObject
from app.documents.schemas import DocumentOut, DocumentRegisterIn, DocumentRegisterOut
from app.documents.security import ALLOWED_MIMES, inspect_and_scan_bytes
from app.documents.storage import ObjectStoragePort
from app.inbox.models import Email
from app.workflows.models import Job, OutboxEvent


def register_quarantined_document(
    db: Session,
    *,
    ctx: TenantContext,
    payload: DocumentRegisterIn,
    storage: ObjectStoragePort,
    settings: Settings,
) -> DocumentRegisterOut:
    """Register a bounded quarantined document upload before receiving raw bytes."""
    normalized_mime = payload.declared_mime.strip().lower().split(";", 1)[0]
    if normalized_mime not in ALLOWED_MIMES:
        raise AppProblemError(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            code="UNSUPPORTED_MEDIA_TYPE",
            title="Unsupported document media type",
            detail="Only PDF, PNG, JPEG, EML, and CSV files are permitted in P0.",
        )
    if payload.expected_bytes > settings.max_upload_bytes:
        raise AppProblemError(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            code="PAYLOAD_TOO_LARGE",
            title="File size exceeds limit",
            detail="Declared file size exceeds the P0 20 MB maximum.",
        )

    if payload.email_id is not None:
        email_exists = db.scalar(
            select(Email.id).where(
                Email.tenant_id == ctx.tenant_id,
                Email.id == payload.email_id,
            )
        )
        if email_exists is None:
            raise AppProblemError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="EMAIL_NOT_FOUND",
                title="Linked email not found",
                detail="No matching email exists in this workspace.",
            )

    obj_id = uuid.uuid4()
    stored_obj = StoredObject(
        tenant_id=ctx.tenant_id,
        id=obj_id,
        object_key=f"{ctx.tenant_id}/{obj_id.hex}",
        sha256="pending",
        size_bytes=payload.expected_bytes,
        declared_mime=normalized_mime,
        detected_mime="pending",
        scan_state="registered",
        retention_deadline=datetime.now(tz=UTC) + timedelta(days=180),
    )
    db.add(stored_obj)
    db.flush()

    doc = Document(
        tenant_id=ctx.tenant_id,
        id=uuid.uuid4(),
        object_id=obj_id,
        email_id=payload.email_id,
        filename=payload.filename[:255],
        doc_type="unknown",
        parse_status="registered",
    )
    db.add(doc)
    db.flush()

    upload_token = storage.issue_signed_token(
        tenant_id=ctx.tenant_id,
        object_id=obj_id,
        purpose="document_upload",
        ttl_seconds=300,
    )
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="document.registered",
        resource_type="document",
        resource_id=str(doc.id),
        policy_result="allowed",
        delta={"declared_mime": normalized_mime, "expected_bytes": payload.expected_bytes},
    )
    return DocumentRegisterOut(
        document_id=doc.id,
        object_id=obj_id,
        parse_status=doc.parse_status,
        upload_token=upload_token,
    )


def complete_quarantined_document(
    db: Session,
    *,
    ctx: TenantContext,
    document_id: uuid.UUID,
    upload_token: str,
    raw_bytes: bytes,
    storage: ObjectStoragePort,
    settings: Settings,
) -> DocumentOut:
    """Verify upload token, persist bytes to quarantine, scan, and queue job if clean."""
    # Locked so one upload cannot be finished twice, with two files or two jobs.
    doc = db.scalar(
        select(Document)
        .where(Document.tenant_id == ctx.tenant_id, Document.id == document_id)
        .with_for_update()
    )
    if doc is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="DOCUMENT_NOT_FOUND",
            title="Document not found",
            detail="No matching document exists in this workspace.",
        )

    stored_obj = db.scalar(
        select(StoredObject).where(
            StoredObject.tenant_id == ctx.tenant_id,
            StoredObject.id == doc.object_id,
        )
    )
    if stored_obj is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="OBJECT_NOT_FOUND",
            title="Stored object not found",
            detail="Associated object registration is missing.",
        )

    if not storage.verify_signed_token(
        upload_token,
        expected_tenant_id=ctx.tenant_id,
        expected_object_id=stored_obj.id,
        expected_purpose="document_upload",
    ):
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="UPLOAD_TOKEN_INVALID",
            title="Invalid upload token",
            detail="Upload token is invalid, expired, or bound to another object.",
        )

    if doc.parse_status != "registered":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="DOCUMENT_ALREADY_COMPLETED",
            title="Upload already finalized",
            detail="This document upload has already been finalized.",
        )

    blob = storage.put_object(tenant_id=ctx.tenant_id, data=raw_bytes)
    stored_obj.object_key = blob.object_key
    stored_obj.sha256 = blob.sha256
    stored_obj.size_bytes = blob.size_bytes

    verdict = inspect_and_scan_bytes(
        raw_bytes,
        filename=doc.filename,
        declared_mime=stored_obj.declared_mime,
        max_bytes=settings.max_upload_bytes,
    )

    if not verdict.passed:
        stored_obj.detected_mime = verdict.detected_mime
        stored_obj.scan_state = "blocked"
        stored_obj.scan_reason = verdict.reason_code
        stored_obj.version += 1
        doc.parse_status = "blocked"
        doc.version += 1
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="user",
            actor_id=str(ctx.user.id),
            action="document.quarantine_blocked",
            resource_type="document",
            resource_id=str(doc.id),
            policy_result="denied",
            delta={"reason": verdict.reason_code, "detected_mime": verdict.detected_mime},
        )
        db.commit()
        telemetry_registry.record_quarantine_blocked(
            reason=verdict.reason_code or "QUARANTINE_BLOCKED"
        )
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code=verdict.reason_code or "QUARANTINE_BLOCKED",
            title="Document blocked by security scan",
            detail=verdict.detail,
        )

    stored_obj.detected_mime = verdict.detected_mime
    stored_obj.scan_state = "clean"
    stored_obj.scan_reason = None
    stored_obj.version += 1
    doc.parse_status = "ready_for_extraction"
    doc.version += 1

    job = Job(
        tenant_id=ctx.tenant_id,
        id=uuid.uuid4(),
        workflow_type="document_scan",
        subject_id=doc.id,
        stage="ready_for_extraction",
        attempts=0,
        max_attempts=3,
        next_run_at=datetime.now(tz=UTC),
        correlation_id=trace_id_ctx.get(),
    )
    db.add(job)
    db.flush()

    db.add(
        OutboxEvent(
            tenant_id=ctx.tenant_id,
            id=uuid.uuid4(),
            job_id=job.id,
            event_type="documents.ready_for_extraction.v1",
            payload_version=1,
            state="pending",
            attempts=0,
            next_run_at=datetime.now(tz=UTC),
        )
    )
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="document.scan_passed",
        resource_type="document",
        resource_id=str(doc.id),
        policy_result="allowed",
        delta={"detected_mime": verdict.detected_mime, "size_bytes": blob.size_bytes},
    )
    return _to_document_out(doc, stored_obj)


def get_document_detail(
    db: Session,
    *,
    ctx: TenantContext,
    document_id: uuid.UUID,
) -> DocumentOut:
    """Fetch a tenant-scoped document and its quarantined object metadata."""
    row = db.execute(
        select(Document, StoredObject)
        .join(
            StoredObject,
            (StoredObject.tenant_id == Document.tenant_id)
            & (StoredObject.id == Document.object_id),
        )
        .where(
            Document.tenant_id == ctx.tenant_id,
            Document.id == document_id,
        )
    ).one_or_none()
    if row is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="DOCUMENT_NOT_FOUND",
            title="Document not found",
            detail="No matching document exists in this workspace.",
        )
    doc, stored_obj = row
    return _to_document_out(doc, stored_obj)


def list_documents(
    db: Session,
    *,
    ctx: TenantContext,
    settings: Settings,
    scan_state: str | None = None,
    cursor: str | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
) -> CursorPage[DocumentOut]:
    """List tenant documents with signed cursors bound to tenant, route and filter."""
    page_size = max(1, min(limit, MAX_PAGE_LIMIT))
    secret = settings.secret_key.get_secret_value()
    route = "documents:list"
    filter_fp = scan_state or ""
    stmt = (
        select(Document, StoredObject)
        .join(
            StoredObject,
            (StoredObject.tenant_id == Document.tenant_id)
            & (StoredObject.id == Document.object_id),
        )
        .where(Document.tenant_id == ctx.tenant_id)
    )
    if scan_state is not None:
        stmt = stmt.where(StoredObject.scan_state == scan_state)
    if cursor is not None:
        last_dt, last_id = decode_cursor(
            cursor,
            secret=secret,
            expected_tenant_id=ctx.tenant_id,
            expected_route=route,
            expected_filter_fingerprint=filter_fp,
        )
        stmt = stmt.where(
            or_(
                Document.created_at < last_dt,
                and_(Document.created_at == last_dt, Document.id < last_id),
            )
        )
    stmt = stmt.order_by(Document.created_at.desc(), Document.id.desc()).limit(page_size + 1)
    rows = db.execute(stmt).all()
    has_more = len(rows) > page_size
    page_rows = rows[:page_size]
    next_cursor: str | None = None
    if has_more and page_rows:
        last_doc = page_rows[-1][0]
        next_cursor = encode_cursor(
            secret=secret,
            tenant_id=ctx.tenant_id,
            route=route,
            created_at=last_doc.created_at,
            item_id=last_doc.id,
            filter_fingerprint=filter_fp,
        )
    return CursorPage(
        items=[_to_document_out(doc, obj) for doc, obj in page_rows],
        next_cursor=next_cursor,
        has_more=has_more,
    )


def _to_document_out(doc: Document, obj: StoredObject) -> DocumentOut:
    return DocumentOut(
        id=doc.id,
        tenant_id=doc.tenant_id,
        object_id=doc.object_id,
        email_id=doc.email_id,
        shipment_id=doc.shipment_id,
        filename=doc.filename,
        doc_type=doc.doc_type,
        revision=doc.revision,
        parse_status=doc.parse_status,
        scan_state=obj.scan_state,
        scan_reason=obj.scan_reason,
        detected_mime=obj.detected_mime,
        size_bytes=obj.size_bytes,
        sha256=obj.sha256,
        created_at=doc.created_at,
        version=doc.version,
    )
