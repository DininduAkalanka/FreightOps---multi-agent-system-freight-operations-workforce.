"""Background Celery tasks; broker payloads are treated strictly as untrusted IDs."""

from __future__ import annotations

import uuid

from workers.celery_app import celery_app


@celery_app.task(name="freightops.system.ping")
def system_ping() -> dict[str, str]:
    """Verify worker task registration and serialization without side effects."""
    return {"status": "pong", "service": "freightops-worker"}


@celery_app.task(name="freightops.workflows.process_job")
def process_outbox_job(tenant_id_str: str, job_id_str: str) -> dict[str, object]:
    """Rehydrate authoritative tenant RLS context from PostgreSQL and execute job step."""
    from app.core.config import get_settings
    from app.core.database import build_engine, build_session_factory, set_tenant_rls_context
    from app.inquiries.service import extract_inquiry_from_email
    from app.workflows.models import Job
    from app.workflows.service import execute_job_step
    from sqlalchemy.orm import Session

    tenant_id = uuid.UUID(tenant_id_str)
    job_id = uuid.UUID(job_id_str)
    settings = get_settings()
    engine = build_engine(settings)
    session_factory = build_session_factory(engine)

    def _m3_dispatch_handler(db_sess: Session, job: Job) -> None:
        if job.workflow_type == "email_intake":
            extract_inquiry_from_email(
                db_sess,
                tenant_id=job.tenant_id,
                email_id=job.subject_id,
                settings=settings,
                correlation_id=job.correlation_id,
                commit=False,
            )

    try:
        with session_factory() as db:
            set_tenant_rls_context(db, tenant_id)
            outcome = execute_job_step(
                db,
                tenant_id=tenant_id,
                job_id=job_id,
                worker_id="celery-worker",
                handler_fn=_m3_dispatch_handler,
            )
            return {
                "job_id": str(outcome.job_id),
                "stage": outcome.stage,
                "attempts": outcome.attempts,
                "deduplicated": outcome.deduplicated,
            }
    finally:
        engine.dispose()
