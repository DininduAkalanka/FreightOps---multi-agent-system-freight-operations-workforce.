"""REST routes for signed email webhook ingestion and tenant-scoped inbox views."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.auth.dependencies import TenantContext, get_db, get_settings_dep, require_roles
from app.core.config import Settings
from app.core.errors import AppProblemError, FieldErrorDetail
from app.core.pagination import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    CursorPage,
    decode_cursor,
    encode_cursor,
)
from app.documents.models import Document
from app.documents.storage import ObjectStoragePort
from app.inbox.models import Email
from app.inbox.schemas import (
    EmailAttachmentSummaryOut,
    EmailClassificationFilter,
    EmailDetailOut,
    EmailScanStateFilter,
    EmailSummaryOut,
    SignedEmailWebhookIn,
    WebhookAckOut,
)
from app.inbox.service import (
    WebhookIngestResult,
    ingest_signed_webhook_email,
    summarize_inbox_emails,
    verify_webhook_signature,
)

router = APIRouter(tags=["inbox"])


def _get_storage(request: Request) -> ObjectStoragePort:
    return request.app.state.object_storage  # type: ignore[no-any-return]


@router.post(
    "/webhooks/email/{provider}",
    response_model=WebhookAckOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def receive_email_webhook(
    provider: str,
    request: Request,
    x_webhook_timestamp: str | None = Header(default=None, alias="X-Webhook-Timestamp"),
    x_webhook_signature: str | None = Header(default=None, alias="X-Webhook-Signature"),
    settings: Settings = Depends(get_settings_dep),
    storage: ObjectStoragePort = Depends(_get_storage),
    db: Session = Depends(get_db),
) -> WebhookAckOut:
    """Authenticate signed forwarding webhook, dedupe, and persist durably (FR-04, TC-04)."""
    raw_body = await request.body()
    verify_webhook_signature(
        raw_body=raw_body,
        timestamp_header=x_webhook_timestamp,
        signature_header=x_webhook_signature,
        secret=settings.webhook_signing_secret.get_secret_value(),
        replay_window_seconds=settings.webhook_replay_window_seconds,
    )

    try:
        payload = SignedEmailWebhookIn.model_validate_json(raw_body)
    except ValidationError as exc:
        field_errors = [
            FieldErrorDetail(
                field=".".join(str(p) for p in err.get("loc", ("body",))),
                reason=str(err.get("msg", "invalid input")),
            )
            for err in exc.errors()
        ]
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVALID_WEBHOOK_PAYLOAD",
            title="Invalid webhook payload",
            detail="Webhook JSON body failed schema validation.",
            errors=field_errors,
        ) from exc

    def ingest_and_commit() -> WebhookIngestResult:
        result = ingest_signed_webhook_email(
            db,
            provider=provider.strip().lower(),
            payload=payload,
            raw_body=raw_body,
            storage=storage,
            settings=settings,
        )
        db.commit()
        return result

    # In a worker thread: storage, scanning and waiting for a copy must not stop other requests.
    result = await run_in_threadpool(ingest_and_commit)
    return WebhookAckOut(
        email_id=result.email_id,
        job_id=result.job_id,
        deduplicated=result.deduplicated,
        scan_state=result.scan_state,
        blocked_attachments=result.blocked_attachments,
    )


@router.get("/emails", response_model=CursorPage[EmailSummaryOut])
def list_inbox_emails(
    cursor: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    scan_state: EmailScanStateFilter | None = Query(default=None),
    classification: EmailClassificationFilter | None = Query(default=None),
    ctx: TenantContext = Depends(
        require_roles("coordinator", "pricing_officer", "reviewer", "manager")
    ),
    settings: Settings = Depends(get_settings_dep),
    db: Session = Depends(get_db),
) -> CursorPage[EmailSummaryOut]:
    """List tenant-scoped inbox messages with triage fields, filters and cursor pagination."""
    secret = settings.secret_key.get_secret_value()
    route = "/api/v1/emails"
    # Bind cursors to the active filters so a page cannot be continued under different ones.
    # Unfiltered cursors keep the empty fingerprint. Values are allowlisted, so "|" is unambiguous.
    filter_fp = (
        f"{scan_state or ''}|{classification or ''}" if scan_state or classification else ""
    )
    stmt = select(Email).where(Email.tenant_id == ctx.tenant_id)
    if scan_state is not None:
        stmt = stmt.where(Email.scan_state == scan_state)
    if classification is not None:
        stmt = stmt.where(Email.classification == classification)
    if cursor is not None:
        c_time, c_id = decode_cursor(
            cursor,
            secret=secret,
            expected_tenant_id=ctx.tenant_id,
            expected_route=route,
            expected_filter_fingerprint=filter_fp,
        )
        stmt = stmt.where(
            or_(
                Email.created_at < c_time,
                and_(Email.created_at == c_time, Email.id < c_id),
            )
        )
    stmt = stmt.order_by(Email.created_at.desc(), Email.id.desc()).limit(limit + 1)
    rows = db.scalars(stmt).all()
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    next_cursor = None
    if has_more and page_rows:
        last = page_rows[-1]
        next_cursor = encode_cursor(
            secret=secret,
            tenant_id=ctx.tenant_id,
            route=route,
            created_at=last.created_at,
            item_id=last.id,
            filter_fingerprint=filter_fp,
        )
    return CursorPage(
        items=summarize_inbox_emails(db, tenant_id=ctx.tenant_id, emails=list(page_rows)),
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.get("/emails/{email_id}", response_model=EmailDetailOut)
def get_inbox_email(
    email_id: uuid.UUID,
    ctx: TenantContext = Depends(
        require_roles("coordinator", "pricing_officer", "reviewer", "manager")
    ),
    db: Session = Depends(get_db),
) -> EmailDetailOut:
    """Get sanitized email detail and linked document scan states (no raw HTML)."""
    email_row = db.scalar(
        select(Email).where(Email.tenant_id == ctx.tenant_id, Email.id == email_id)
    )
    if email_row is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="EMAIL_NOT_FOUND",
            title="Email not found",
            detail="No matching email exists in this workspace.",
        )

    docs = db.scalars(
        select(Document)
        .where(Document.tenant_id == ctx.tenant_id, Document.email_id == email_row.id)
        .order_by(Document.created_at.asc(), Document.id.asc())
    ).all()

    return EmailDetailOut(
        id=email_row.id,
        tenant_id=email_row.tenant_id,
        provider=email_row.provider,
        message_id=email_row.message_id,
        sender=email_row.sender,
        recipient_alias=email_row.recipient_alias,
        subject=email_row.subject,
        sanitized_text_preview=email_row.sanitized_text_preview,
        classification=email_row.classification,
        scan_state=email_row.scan_state,
        received_at=email_row.received_at,
        attachments=[EmailAttachmentSummaryOut.model_validate(d) for d in docs],
    )
