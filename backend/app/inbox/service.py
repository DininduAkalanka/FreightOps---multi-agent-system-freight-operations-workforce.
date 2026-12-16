"""Signed email webhook verification, deduplication, and durable quarantine intake (FR-04)."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.core.config import Settings
from app.core.database import (
    lock_until_transaction_ends,
    set_inbound_alias_lookup_rls_context,
    set_tenant_rls_context,
)
from app.core.errors import AppProblemError
from app.core.logging import trace_id_ctx
from app.documents.models import Document, StoredObject
from app.documents.security import inspect_and_scan_bytes, scrub_email_html
from app.documents.storage import ObjectStoragePort
from app.inbox.models import Email
from app.inbox.schemas import EmailReviewReason, EmailSummaryOut, SignedEmailWebhookIn
from app.inquiries.models import Inquiry
from app.organizations.models import InboundAlias
from app.workflows.models import Job, OutboxEvent


@dataclass(frozen=True)
class WebhookIngestResult:
    email_id: uuid.UUID
    job_id: uuid.UUID
    deduplicated: bool
    scan_state: str
    blocked_attachments: int


def verify_webhook_signature(
    *,
    raw_body: bytes,
    timestamp_header: str | None,
    signature_header: str | None,
    secret: str,
    replay_window_seconds: int,
    now_epoch: int | None = None,
) -> None:
    """Verify HMAC-SHA256 webhook signature on raw body + replay window timestamp (TC-04)."""
    if not timestamp_header or not signature_header:
        raise AppProblemError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="WEBHOOK_AUTH_MISSING",
            title="Webhook authentication required",
            detail="Missing webhook timestamp or signature header.",
        )

    try:
        ts = int(timestamp_header.strip())
    except ValueError as exc:
        raise AppProblemError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="WEBHOOK_TIMESTAMP_INVALID",
            title="Invalid webhook timestamp",
            detail="Webhook timestamp must be a valid UNIX epoch integer.",
        ) from exc

    current = int(time.time()) if now_epoch is None else now_epoch
    if abs(current - ts) > replay_window_seconds:
        raise AppProblemError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="WEBHOOK_TIMESTAMP_EXPIRED",
            title="Webhook delivery expired",
            detail="Webhook timestamp is outside the permitted replay window.",
        )

    signed_payload = f"{ts}.".encode("ascii") + raw_body
    expected_sig = hmac.new(
        secret.encode("utf-8"),
        signed_payload,
        hashlib.sha256,
    ).hexdigest()
    provided_sig = signature_header.strip().removeprefix("sha256=").lower()
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise AppProblemError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="WEBHOOK_SIGNATURE_INVALID",
            title="Webhook signature verification failed",
            detail="Invalid webhook signature.",
        )


def ingest_signed_webhook_email(
    db: Session,
    *,
    provider: str,
    payload: SignedEmailWebhookIn,
    raw_body: bytes,
    storage: ObjectStoragePort,
    settings: Settings,
) -> WebhookIngestResult:
    """Persist verified inbound email + quarantined attachments + job/outbox atomically."""
    if len(payload.attachments) > settings.max_email_attachments:
        raise AppProblemError(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            code="TOO_MANY_ATTACHMENTS",
            title="Attachment limit exceeded",
            detail="Email exceeds maximum allowed attachment count.",
        )

    normalized_alias = payload.recipient_alias.strip().lower()
    set_inbound_alias_lookup_rls_context(
        db,
        alias_address=normalized_alias,
        provider=provider,
        account_id=payload.account_id,
    )
    alias = db.scalar(
        select(InboundAlias).where(
            InboundAlias.alias_address == normalized_alias,
            InboundAlias.provider == provider,
            InboundAlias.provider_account_binding == payload.account_id,
            InboundAlias.enabled.is_(True),
        )
    )
    if alias is None:
        # Reject unknown/unbound alias without disclosing tenant existence (TC-04).
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="WEBHOOK_ALIAS_REJECTED",
            title="Inbound routing rejected",
            detail="Inbound alias is not bound to this provider account.",
        )

    tenant_id = alias.tenant_id
    set_tenant_rls_context(db, tenant_id)

    # Deduplicate provider delivery within tenant (FR-04, TC-04). A copy delivered at the same
    # moment waits, so it never writes a second raw email to storage that no record points to.
    lock_until_transaction_ends(
        db, "email", str(tenant_id), provider, payload.account_id, payload.provider_event_id
    )
    existing_email = db.scalar(
        select(Email).where(
            Email.tenant_id == tenant_id,
            Email.provider == provider,
            Email.account_id == payload.account_id,
            Email.provider_event_id == payload.provider_event_id,
        )
    )
    if existing_email is not None:
        existing_job = db.scalar(
            select(Job).where(
                Job.tenant_id == tenant_id,
                Job.workflow_type == "email_intake",
                Job.subject_id == existing_email.id,
            )
        )
        job_id = existing_job.id if existing_job is not None else uuid.uuid4()
        return WebhookIngestResult(
            email_id=existing_email.id,
            job_id=job_id,
            deduplicated=True,
            scan_state=existing_email.scan_state,
            blocked_attachments=0,
        )

    # Persist raw webhook payload as quarantined stored_object (BR-02).
    retention_deadline = datetime.now(tz=UTC) + timedelta(days=180)
    raw_blob = storage.put_object(tenant_id=tenant_id, data=raw_body)
    raw_obj = StoredObject(
        tenant_id=tenant_id,
        id=uuid.uuid4(),
        object_key=raw_blob.object_key,
        sha256=raw_blob.sha256,
        size_bytes=raw_blob.size_bytes,
        declared_mime="application/json",
        detected_mime="application/json",
        scan_state="clean",
        retention_deadline=retention_deadline,
    )
    db.add(raw_obj)
    db.flush()

    source_text = payload.text_body.strip() or payload.html_body
    sanitized_preview = scrub_email_html(source_text)

    email_record = Email(
        tenant_id=tenant_id,
        id=uuid.uuid4(),
        provider=provider,
        account_id=payload.account_id,
        provider_event_id=payload.provider_event_id,
        message_id=payload.message_id,
        received_at=payload.received_at,
        sender=payload.sender.strip().lower(),
        recipient_alias=normalized_alias,
        subject=payload.subject.strip(),
        sanitized_text_preview=sanitized_preview,
        raw_object_id=raw_obj.id,
        classification="pending",
        scan_state="clean",
    )
    db.add(email_record)
    db.flush()

    blocked_count = 0
    for att in payload.attachments:
        try:
            att_bytes = base64.b64decode(att.content_base64, validate=True)
        except (binascii.Error, ValueError):
            att_bytes = b""

        att_blob = storage.put_object(tenant_id=tenant_id, data=att_bytes)
        verdict = inspect_and_scan_bytes(
            att_bytes,
            filename=att.filename,
            declared_mime=att.declared_mime,
            max_bytes=settings.max_upload_bytes,
        )
        if not verdict.passed:
            blocked_count += 1
        att_obj = StoredObject(
            tenant_id=tenant_id,
            id=uuid.uuid4(),
            object_key=att_blob.object_key,
            sha256=att_blob.sha256,
            size_bytes=att_blob.size_bytes,
            declared_mime=att.declared_mime.strip().lower(),
            detected_mime=verdict.detected_mime,
            scan_state="clean" if verdict.passed else "blocked",
            scan_reason=verdict.reason_code,
            retention_deadline=retention_deadline,
        )
        db.add(att_obj)
        db.flush()

        doc = Document(
            tenant_id=tenant_id,
            id=uuid.uuid4(),
            object_id=att_obj.id,
            email_id=email_record.id,
            filename=att.filename[:255],
            doc_type="unknown",
            parse_status="ready_for_extraction" if verdict.passed else "blocked",
        )
        db.add(doc)

    if blocked_count > 0:
        email_record.scan_state = "partial_blocked"

    job = Job(
        tenant_id=tenant_id,
        id=uuid.uuid4(),
        workflow_type="email_intake",
        subject_id=email_record.id,
        stage="quarantined",
        attempts=0,
        max_attempts=3,
        next_run_at=datetime.now(tz=UTC),
        correlation_id=trace_id_ctx.get(),
    )
    db.add(job)
    db.flush()

    outbox = OutboxEvent(
        tenant_id=tenant_id,
        id=uuid.uuid4(),
        job_id=job.id,
        event_type="inbox.email_ingested.v1",
        payload_version=1,
        state="pending",
        attempts=0,
        next_run_at=datetime.now(tz=UTC),
    )
    db.add(outbox)

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_kind="system",
        actor_id=f"webhook:{provider}",
        action="email.ingested",
        resource_type="email",
        resource_id=str(email_record.id),
        policy_result="allowed",
        delta={
            "provider": provider,
            "attachments": len(payload.attachments),
            "blocked_attachments": blocked_count,
        },
    )

    return WebhookIngestResult(
        email_id=email_record.id,
        job_id=job.id,
        deduplicated=False,
        scan_state=email_record.scan_state,
        blocked_attachments=blocked_count,
    )


def sign_webhook_body(body: dict[str, object], *, timestamp: int, secret: str) -> tuple[bytes, str]:
    """Helper to produce canonical raw JSON bytes + HMAC signature for tests/clients."""
    raw = json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8")
    sig = hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.".encode("ascii") + raw,
        hashlib.sha256,
    ).hexdigest()
    return raw, f"sha256={sig}"


def derive_email_review_reasons(
    *,
    scan_state: str,
    classification: str,
    inquiry_review_required: bool | None,
) -> list[EmailReviewReason]:
    """Return deterministic reasons a message still needs human attention (UX inbox triage).

    Reasons are fixed codes derived from stored state only; no message or model text is echoed.
    `inquiry_review_required` is None when no inquiry has been extracted from the message.
    """
    reasons: list[EmailReviewReason] = []
    if scan_state == "partial_blocked":
        reasons.append("attachment_blocked")
    elif scan_state != "clean":
        reasons.append("scan_pending")
    if classification == "pending":
        reasons.append("unclassified")
    elif classification == "unknown":
        reasons.append("unknown_type")
    if inquiry_review_required:
        reasons.append("inquiry_review_required")
    return reasons


def summarize_inbox_emails(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    emails: list[Email],
) -> list[EmailSummaryOut]:
    """Build inbox rows with the latest linked inquiry and review reasons in one tenant query."""
    latest_inquiry: dict[uuid.UUID, tuple[uuid.UUID, bool]] = {}
    email_ids = [e.id for e in emails]
    if email_ids:
        rows = db.execute(
            select(Inquiry.email_id, Inquiry.id, Inquiry.review_required)
            .where(Inquiry.tenant_id == tenant_id, Inquiry.email_id.in_(email_ids))
            .order_by(Inquiry.created_at.asc(), Inquiry.id.asc())
        ).all()
        for email_id, inquiry_id, review_required in rows:
            if email_id is not None:
                latest_inquiry[email_id] = (inquiry_id, bool(review_required))

    summaries: list[EmailSummaryOut] = []
    for email in emails:
        linked = latest_inquiry.get(email.id)
        summaries.append(
            EmailSummaryOut.model_validate(email).model_copy(
                update={
                    "linked_inquiry_id": linked[0] if linked else None,
                    "review_reasons": derive_email_review_reasons(
                        scan_state=email.scan_state,
                        classification=email.classification,
                        inquiry_review_required=linked[1] if linked else None,
                    ),
                }
            )
        )
    return summaries
