"""Background Celery tasks; broker payloads are treated strictly as untrusted IDs."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING

from workers.celery_app import celery_app

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.workflows.models import Job
    from sqlalchemy.orm import Session, sessionmaker

_LOG = logging.getLogger(__name__)

_NON_RETRYABLE_PROBLEM_CODES: frozenset[str] = frozenset(
    {
        "FEATURE_DISABLED",
        "OAUTH_TOKEN_REVOKED",
        "CONNECTION_REVOKED",
        "MAIL_CONNECTION_NOT_FOUND",
        "SHIPMENT_NOT_FOUND",
        "KNOWLEDGE_DOCUMENT_NOT_FOUND",
        "KNOWLEDGE_REVOKED",
        "KNOWLEDGE_NOT_APPROVED",
        "TRACKING_UNAUTHORIZED",
        "EMAIL_NOT_FOUND",
    }
)


class _PermanentWorkflowError(RuntimeError):
    """Non-retryable workflow exception instructing execute_job_step to dead-letter immediately."""

    retryable = False

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _dispatch_job_handler(db_sess: Session, job: Job, *, settings: Settings) -> None:
    """Execute authoritative DB-backed P0/P1 workflow handlers under active tenant RLS."""
    from app.core.errors import AppProblemError
    from app.documents.storage import build_storage_adapter
    from app.inquiries.service import extract_inquiry_from_email
    from app.knowledge.service import refresh_knowledge_document_embeddings
    from app.native_mail.service import sync_native_mailbox
    from app.tracking.service import sync_shipment_tracking

    if job.workflow_type == "document_scan":
        # The upload request already scanned the file; a person starts the extraction.
        return
    try:
        if job.workflow_type == "email_intake":
            extract_inquiry_from_email(
                db_sess,
                tenant_id=job.tenant_id,
                email_id=job.subject_id,
                settings=settings,
                correlation_id=job.correlation_id,
                commit=False,
            )
            return
        if job.workflow_type == "native_mail_sync":
            sync_native_mailbox(
                db_sess,
                settings=settings,
                object_storage=build_storage_adapter(settings),
                connection_id=job.subject_id,
                tenant_id=job.tenant_id,
                correlation_id=job.correlation_id,
                commit=False,
            )
            return
        if job.workflow_type == "tracking_refresh":
            sync_shipment_tracking(
                db_sess,
                settings=settings,
                shipment_id=job.subject_id,
                tenant_id=job.tenant_id,
                correlation_id=job.correlation_id,
                commit=False,
            )
            return
        if job.workflow_type == "knowledge_embedding_refresh":
            refresh_knowledge_document_embeddings(
                db_sess,
                settings=settings,
                tenant_id=job.tenant_id,
                document_id=job.subject_id,
                correlation_id=job.correlation_id,
                commit=False,
            )
            return
    except AppProblemError as exc:
        if exc.code in _NON_RETRYABLE_PROBLEM_CODES:
            raise _PermanentWorkflowError(exc.code, exc.detail) from exc
        raise

    raise _PermanentWorkflowError(
        "UNKNOWN_WORKFLOW_TYPE",
        f"Unsupported workflow_type '{job.workflow_type}'.",
    )


def run_outbox_job_with_session(
    session_factory: sessionmaker[Session],
    *,
    settings: Settings,
    tenant_id: uuid.UUID,
    job_id: uuid.UUID,
    worker_id: str = "celery-worker",
) -> dict[str, object]:
    """Execute one fenced workflow job cleanly inside tenant RLS session boundaries."""
    from app.core.database import set_tenant_rls_context
    from app.workflows.service import execute_job_step

    with session_factory() as db:
        set_tenant_rls_context(db, tenant_id)
        outcome = execute_job_step(
            db,
            tenant_id=tenant_id,
            job_id=job_id,
            worker_id=worker_id,
            handler_fn=lambda sess, job: _dispatch_job_handler(sess, job, settings=settings),
        )
        return {
            "job_id": str(outcome.job_id),
            "stage": outcome.stage,
            "attempts": outcome.attempts,
            "deduplicated": outcome.deduplicated,
        }


def run_outbox_relay_with_session(
    session_factory: sessionmaker[Session],
    *,
    tenant_id: uuid.UUID,
    dispatch_fn: Callable[[uuid.UUID, uuid.UUID, str], None],
    batch_limit: int = 50,
) -> dict[str, object]:
    """Relay due pending outbox events for a single tenant under RLS."""
    from app.core.database import set_tenant_rls_context
    from app.workflows.service import relay_pending_outbox_events

    with session_factory() as db:
        set_tenant_rls_context(db, tenant_id)
        published = relay_pending_outbox_events(
            db,
            tenant_id=tenant_id,
            dispatch_fn=dispatch_fn,
            batch_limit=batch_limit,
        )
        db.commit()
        return {"tenant_id": str(tenant_id), "published_count": published}


def relay_all_tenant_outboxes(
    session_factory: sessionmaker[Session],
    *,
    dispatch_fn: Callable[[uuid.UUID, uuid.UUID, str], None],
    batch_limit: int = 50,
) -> dict[str, int]:
    """Relay every active tenant's due outbox events, one tenant per transaction.

    Only tenant IDs are read without a tenant context (the organizations table holds no
    tenant records); each relay then runs under that tenant's RLS context alone.
    """
    from app.organizations.models import Organization
    from sqlalchemy import select

    with session_factory() as db:
        tenant_ids = list(
            db.scalars(
                select(Organization.id)
                .where(Organization.status == "active")
                .order_by(Organization.id)
            ).all()
        )

    published = 0
    failed = 0
    for tenant_id in tenant_ids:
        try:
            result = run_outbox_relay_with_session(
                session_factory,
                tenant_id=tenant_id,
                dispatch_fn=dispatch_fn,
                batch_limit=batch_limit,
            )
            published += int(str(result["published_count"]))
        except Exception:  # noqa: BLE001 - isolation boundary; logged below
            # One tenant's problem must not stop the others; its events stay pending.
            failed += 1
            _LOG.exception("Outbox relay failed for tenant %s", tenant_id)
    return {"tenants": len(tenant_ids), "published": published, "failed_tenants": failed}


def purge_all_tenant_retry_keys(
    session_factory: sessionmaker[Session],
    *,
    now: datetime | None = None,
) -> dict[str, int]:
    """Delete saved Idempotency-Keys past their lifetime, one tenant per transaction.

    Every tenant is cleaned, active or not; each delete runs under that tenant's RLS context.
    """
    from app.core.database import set_tenant_rls_context
    from app.core.idempotency import purge_expired_idempotency_records
    from app.organizations.models import Organization
    from sqlalchemy import select

    with session_factory() as db:
        tenant_ids = list(db.scalars(select(Organization.id).order_by(Organization.id)).all())

    removed = 0
    failed = 0
    for tenant_id in tenant_ids:
        try:
            with session_factory() as db:
                set_tenant_rls_context(db, tenant_id)
                removed += purge_expired_idempotency_records(db, tenant_id=tenant_id, now=now)
                db.commit()
        except Exception:  # noqa: BLE001 - isolation boundary; logged below
            failed += 1
            _LOG.exception("Retry-key cleanup failed for tenant %s", tenant_id)
    return {"tenants": len(tenant_ids), "removed": removed, "failed_tenants": failed}


@celery_app.task(name="freightops.system.ping")
def system_ping() -> dict[str, str]:
    """Verify worker task registration and serialization without side effects."""
    return {"status": "pong", "service": "freightops-worker"}


@celery_app.task(name="freightops.workflows.process_job")
def process_outbox_job(tenant_id_str: str, job_id_str: str) -> dict[str, object]:
    """Rehydrate authoritative tenant RLS context from PostgreSQL and execute job step."""
    from app.core.config import get_settings
    from app.core.database import build_engine, build_session_factory

    tenant_id = uuid.UUID(tenant_id_str)
    job_id = uuid.UUID(job_id_str)
    settings = get_settings()
    engine = build_engine(settings)
    session_factory = build_session_factory(engine)
    try:
        return run_outbox_job_with_session(
            session_factory,
            settings=settings,
            tenant_id=tenant_id,
            job_id=job_id,
            worker_id="celery-worker",
        )
    finally:
        engine.dispose()


@celery_app.task(name="freightops.workflows.relay_outbox")
def relay_tenant_outbox(tenant_id_str: str, batch_limit: int = 50) -> dict[str, object]:
    """Relay pending tenant outbox events asynchronously via Celery broker."""
    from app.core.config import get_settings
    from app.core.database import build_engine, build_session_factory

    tenant_id = uuid.UUID(tenant_id_str)
    settings = get_settings()
    engine = build_engine(settings)
    session_factory = build_session_factory(engine)
    try:
        return run_outbox_relay_with_session(
            session_factory,
            tenant_id=tenant_id,
            batch_limit=batch_limit,
            dispatch_fn=lambda tid, jid, _evt: process_outbox_job.delay(str(tid), str(jid)),
        )
    finally:
        engine.dispose()


@celery_app.task(name="freightops.workflows.relay_all_outboxes")
def relay_all_outboxes(batch_limit: int = 50) -> dict[str, int]:
    """Scheduled by `celery beat` when ENABLE_JOB_SCHEDULER is true."""
    from app.core.config import get_settings
    from app.core.database import build_engine, build_session_factory

    settings = get_settings()
    engine = build_engine(settings)
    try:
        return relay_all_tenant_outboxes(
            build_session_factory(engine),
            batch_limit=batch_limit,
            dispatch_fn=lambda tid, jid, _evt: process_outbox_job.delay(str(tid), str(jid)),
        )
    finally:
        engine.dispose()


@celery_app.task(name="freightops.maintenance.purge_retry_keys")
def purge_retry_keys() -> dict[str, int]:
    """Scheduled hourly by `celery beat` when ENABLE_JOB_SCHEDULER is true."""
    from app.core.config import get_settings
    from app.core.database import build_engine, build_session_factory

    engine = build_engine(get_settings())
    try:
        return purge_all_tenant_retry_keys(build_session_factory(engine))
    finally:
        engine.dispose()
