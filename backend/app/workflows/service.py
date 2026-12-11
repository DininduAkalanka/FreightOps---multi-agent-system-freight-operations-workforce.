"""Durable outbox relay, fencing-token job leases, bounded retries, and DLQ (FR-22, TC-21)."""

from __future__ import annotations

import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import status
from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.dependencies import TenantContext
from app.core.errors import AppProblemError
from app.core.telemetry import telemetry_registry
from app.workflows.models import Job, OutboxEvent

_TERMINAL_OR_BLOCKED_STAGES = frozenset({"completed", "blocked", "dead_letter"})


# A job that kills every worker running it must stop being delivered.
_WORKER_LOST = "WORKER_LOST"


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def _lease_is_active(job: Job, now: datetime) -> bool:
    return job.lease_until is not None and _as_utc(job.lease_until) > now


def _schedule_dispatch(db: Session, job: Job, *, reason: str, run_at: datetime) -> None:
    """Queue another delivery of the job; extra deliveries are harmless."""
    db.add(
        OutboxEvent(
            tenant_id=job.tenant_id,
            id=uuid.uuid4(),
            job_id=job.id,
            event_type=f"workflows.{job.workflow_type}.{reason}.v1",
            payload_version=1,
            state="pending",
            attempts=0,
            next_run_at=run_at,
        )
    )


@dataclass(frozen=True)
class JobExecutionOutcome:
    job_id: uuid.UUID
    stage: str
    attempts: int
    fencing_token: int
    deduplicated: bool = False
    stale_lease: bool = False


def relay_pending_outbox_events(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    dispatch_fn: Callable[[uuid.UUID, uuid.UUID, str], None],
    now: datetime | None = None,
    batch_limit: int = 50,
) -> int:
    """Publish pending outbox events; acknowledge only after broker dispatch succeeds (ADR-003)."""
    current_time = now or datetime.now(tz=UTC)
    events = db.scalars(
        select(OutboxEvent)
        .where(
            OutboxEvent.tenant_id == tenant_id,
            OutboxEvent.state == "pending",
            OutboxEvent.next_run_at <= current_time,
        )
        .order_by(OutboxEvent.created_at.asc(), OutboxEvent.id.asc())
        .limit(batch_limit)
    ).all()

    published_count = 0
    for evt in events:
        try:
            dispatch_fn(evt.tenant_id, evt.job_id, evt.event_type)
            evt.state = "published"
            evt.attempts += 1
            evt.updated_at = current_time
            published_count += 1
        except Exception:
            evt.attempts += 1
            delay_seconds = min(300, 2 ** min(evt.attempts, 6))
            evt.next_run_at = current_time + timedelta(seconds=delay_seconds)
            evt.updated_at = current_time
    return published_count


def claim_job_lease(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    job_id: uuid.UUID,
    worker_id: str,
    lease_seconds: int = 60,
    now: datetime | None = None,
) -> Job | None:
    """Atomically claim a runnable job lease using fencing-token CAS (TC-21)."""
    current_time = now or datetime.now(tz=UTC)
    job = db.scalar(
        select(Job).where(Job.tenant_id == tenant_id, Job.id == job_id)
    )
    if job is None:
        return None
    if job.stage in _TERMINAL_OR_BLOCKED_STAGES:
        return None
    if _lease_is_active(job, current_time):
        return None
    if _as_utc(job.next_run_at) > current_time:
        return None

    old_fencing = job.fencing_token
    new_fencing = old_fencing + 1
    new_lease_until = current_time + timedelta(seconds=lease_seconds)

    result = db.execute(
        update(Job)
        .where(
            Job.tenant_id == tenant_id,
            Job.id == job_id,
            Job.fencing_token == old_fencing,
            Job.stage.notin_(_TERMINAL_OR_BLOCKED_STAGES),
            or_(Job.lease_until.is_(None), Job.lease_until <= current_time),
        )
        .values(
            stage="processing",
            attempts=job.attempts + 1,
            lease_owner=worker_id,
            lease_until=new_lease_until,
            fencing_token=new_fencing,
            version=job.version + 1,
            updated_at=current_time,
        )
        .execution_options(synchronize_session=False)
    )
    rowcount = getattr(result, "rowcount", 0) or 0
    if rowcount != 1:
        return None

    db.expire(job)
    return db.scalar(select(Job).where(Job.tenant_id == tenant_id, Job.id == job_id))


def complete_leased_job(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    job_id: uuid.UUID,
    expected_fencing_token: int,
    next_stage: str = "completed",
    now: datetime | None = None,
) -> bool:
    """Finalize a leased job ONLY if the caller still holds the active fencing token."""
    current_time = now or datetime.now(tz=UTC)
    result = db.execute(
        update(Job)
        .where(
            and_(
                Job.tenant_id == tenant_id,
                Job.id == job_id,
                Job.fencing_token == expected_fencing_token,
            )
        )
        .values(
            stage=next_stage,
            lease_owner=None,
            lease_until=None,
            last_error_code=None,
            version=Job.version + 1,
            updated_at=current_time,
        )
        .execution_options(synchronize_session=False)
    )
    return (getattr(result, "rowcount", 0) or 0) == 1


def record_job_failure(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    job_id: uuid.UUID,
    expected_fencing_token: int,
    error_code: str,
    retryable: bool = True,
    now: datetime | None = None,
) -> str:
    """Apply bounded retry backoff or move exhausted job to dead_letter (FR-22, TC-21)."""
    current_time = now or datetime.now(tz=UTC)
    job = db.scalar(
        select(Job).where(
            Job.tenant_id == tenant_id,
            Job.id == job_id,
            Job.fencing_token == expected_fencing_token,
        )
    )
    if job is None:
        return "stale_lease"

    exhausted = (not retryable) or (job.attempts >= job.max_attempts)
    new_stage = "dead_letter" if exhausted else "retry_scheduled"
    jitter = 0.8 + (secrets.randbelow(41) / 100.0)
    backoff_seconds = round((2 ** min(job.attempts, 5)) * jitter, 2)
    next_run = current_time if exhausted else current_time + timedelta(seconds=backoff_seconds)

    db.execute(
        update(Job)
        .where(
            Job.tenant_id == tenant_id,
            Job.id == job_id,
            Job.fencing_token == expected_fencing_token,
        )
        .values(
            stage=new_stage,
            lease_owner=None,
            lease_until=None,
            last_error_code=error_code[:64],
            next_run_at=next_run,
            version=Job.version + 1,
            updated_at=current_time,
        )
        .execution_options(synchronize_session=False)
    )

    if not exhausted:
        _schedule_dispatch(db, job, reason="retry", run_at=next_run)
    else:
        telemetry_registry.adjust_jobs_dlq(1)
        record_audit_event(
            db,
            tenant_id=tenant_id,
            actor_kind="worker",
            actor_id=job.lease_owner or "worker",
            action="job.dead_lettered",
            resource_type="job",
            resource_id=str(job.id),
            policy_result="denied",
            delta={"error_code": error_code[:64], "attempts": job.attempts},
            correlation_id=job.correlation_id,
        )
    return new_stage


def execute_job_step(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    job_id: uuid.UUID,
    worker_id: str,
    handler_fn: Callable[[Session, Job], None],
    now: datetime | None = None,
) -> JobExecutionOutcome:
    """Run a job step idempotently under lease fencing and bounded retry semantics."""
    existing = db.scalar(select(Job).where(Job.tenant_id == tenant_id, Job.id == job_id))
    if existing is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="JOB_NOT_FOUND",
            title="Job not found",
            detail="No matching workflow job exists in this workspace.",
        )

    if existing.stage == "completed":
        return JobExecutionOutcome(
            job_id=existing.id,
            stage=existing.stage,
            attempts=existing.attempts,
            fencing_token=existing.fencing_token,
            deduplicated=True,
        )

    current_time = now or datetime.now(tz=UTC)
    if (
        existing.stage == "processing"
        and existing.attempts >= existing.max_attempts
        and not _lease_is_active(existing, current_time)
    ):
        # Every attempt ended without a result, so the workers running it were lost.
        fencing = existing.fencing_token
        attempts = existing.attempts
        stage = record_job_failure(
            db,
            tenant_id=tenant_id,
            job_id=job_id,
            expected_fencing_token=fencing,
            error_code=_WORKER_LOST,
            retryable=False,
            now=now,
        )
        db.commit()
        return JobExecutionOutcome(
            job_id=job_id, stage=stage, attempts=attempts, fencing_token=fencing
        )

    claimed = claim_job_lease(
        db,
        tenant_id=tenant_id,
        job_id=job_id,
        worker_id=worker_id,
        now=now,
    )
    if claimed is None:
        return JobExecutionOutcome(
            job_id=existing.id,
            stage=existing.stage,
            attempts=existing.attempts,
            fencing_token=existing.fencing_token,
            stale_lease=True,
        )

    fencing = claimed.fencing_token
    if claimed.lease_until is not None:
        # If this worker dies, the job is delivered again once its lease has ended.
        _schedule_dispatch(db, claimed, reason="recover", run_at=_as_utc(claimed.lease_until))
    db.commit()

    try:
        handler_fn(db, claimed)
        updated = complete_leased_job(
            db,
            tenant_id=tenant_id,
            job_id=job_id,
            expected_fencing_token=fencing,
            now=now,
        )
        if not updated:
            # Another worker took the job over; keeping this result would apply it twice.
            attempts = claimed.attempts
            db.rollback()
            return JobExecutionOutcome(
                job_id=job_id,
                stage="stale",
                attempts=attempts,
                fencing_token=fencing,
                stale_lease=True,
            )
        db.commit()
        return JobExecutionOutcome(
            job_id=job_id,
            stage="completed",
            attempts=claimed.attempts,
            fencing_token=fencing,
        )
    except Exception as exc:
        db.rollback()
        err_code = getattr(exc, "code", type(exc).__name__)
        retryable = bool(getattr(exc, "retryable", True))
        new_stage = record_job_failure(
            db,
            tenant_id=tenant_id,
            job_id=job_id,
            expected_fencing_token=fencing,
            error_code=str(err_code),
            retryable=retryable,
            now=now,
        )
        db.commit()
        return JobExecutionOutcome(
            job_id=job_id,
            stage=new_stage,
            attempts=claimed.attempts,
            fencing_token=fencing,
        )


def retry_dead_letter_job(
    db: Session,
    *,
    ctx: TenantContext,
    job_id: uuid.UUID,
) -> Job:
    """Safely replay a dead-lettered/failed job after operator inspection (FR-22, TC-21)."""
    job = db.scalar(
        select(Job).where(Job.tenant_id == ctx.tenant_id, Job.id == job_id).with_for_update()
    )
    if job is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="JOB_NOT_FOUND",
            title="Job not found",
            detail="No matching workflow job exists in this workspace.",
        )

    if job.stage == "completed":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="JOB_ALREADY_COMPLETED",
            title="Completed job cannot be replayed",
            detail="Completed jobs are immutable to prevent duplicate effects.",
        )
    now = datetime.now(tz=UTC)
    stuck = job.stage == "processing" and not _lease_is_active(job, now)
    if job.stage not in {"dead_letter", "failed", "retry_scheduled"} and not stuck:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="JOB_NOT_RETRIABLE",
            title="Job cannot be retried in current state",
            detail=f"Job stage '{job.stage}' is not eligible for operator replay.",
        )

    was_dead_letter = job.stage == "dead_letter"
    job.stage = "quarantined"
    job.attempts = 0
    job.lease_owner = None
    job.lease_until = None
    job.last_error_code = None
    job.next_run_at = now
    job.version += 1
    if was_dead_letter:
        telemetry_registry.adjust_jobs_dlq(-1)

    _schedule_dispatch(db, job, reason="replay", run_at=now)
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="job.operator_retried",
        resource_type="job",
        resource_id=str(job.id),
        policy_result="allowed",
        delta={"workflow_type": job.workflow_type},
    )
    return job


def enqueue_workflow_job(
    db: Session,
    *,
    ctx: TenantContext,
    workflow_type: str,
    subject_id: uuid.UUID,
    max_attempts: int = 3,
    correlation_id: str | None = None,
) -> Job:
    """Create a durable queued job and pending outbox event atomically (FR-22)."""
    now = datetime.now(tz=UTC)
    corr = (correlation_id or f"job-{uuid.uuid4()}")[:64]
    job = Job(
        tenant_id=ctx.tenant_id,
        id=uuid.uuid4(),
        workflow_type=workflow_type,
        subject_id=subject_id,
        stage="queued",
        attempts=0,
        max_attempts=max_attempts,
        next_run_at=now,
        correlation_id=corr,
    )
    db.add(job)
    db.flush()

    db.add(
        OutboxEvent(
            tenant_id=ctx.tenant_id,
            id=uuid.uuid4(),
            job_id=job.id,
            event_type=f"workflows.{workflow_type}.v1",
            payload_version=1,
            state="pending",
            attempts=0,
            next_run_at=now,
        )
    )
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="job.enqueued",
        resource_type="job",
        resource_id=str(job.id),
        policy_result="allowed",
        delta={"workflow_type": workflow_type, "subject_id": str(subject_id)},
        correlation_id=corr,
    )
    return job
