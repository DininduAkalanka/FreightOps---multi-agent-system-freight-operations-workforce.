"""REST routes for workflow job inspection and safe operator replay."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.auth.dependencies import TenantContext, get_db, get_settings_dep, require_roles
from app.core.config import Settings
from app.core.errors import AppProblemError
from app.core.pagination import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    CursorPage,
    decode_cursor,
    encode_cursor,
)
from app.workflows.models import Job
from app.workflows.schemas import JobEnqueueIn, JobOut
from app.workflows.service import enqueue_workflow_job, retry_dead_letter_job

router = APIRouter(tags=["workflows"])

_READ_ROLES = ("coordinator", "pricing_officer", "reviewer", "manager", "tenant_admin")
JobStage = Literal[
    "queued",
    "quarantined",
    "processing",
    "retry_scheduled",
    "failed",
    "dead_letter",
    "blocked",
    "completed",
]


@router.post("/jobs", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def enqueue_job_endpoint(
    payload: JobEnqueueIn,
    request: Request,
    ctx: TenantContext = Depends(require_roles("coordinator", "manager", "tenant_admin")),
    db: Session = Depends(get_db),
) -> JobOut:
    """Enqueue an asynchronous P0/P1 workflow job into the tenant outbox (FR-22)."""
    job = enqueue_workflow_job(
        db,
        ctx=ctx,
        workflow_type=payload.workflow_type,
        subject_id=payload.subject_id,
        max_attempts=payload.max_attempts,
        correlation_id=getattr(request.state, "trace_id", None),
    )
    db.commit()
    db.refresh(job)
    return JobOut.model_validate(job)


@router.get("/jobs", response_model=CursorPage[JobOut])
def list_jobs_endpoint(
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    stage: JobStage | None = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
) -> CursorPage[JobOut]:
    """List the workspace's workflow jobs, newest first, optionally by stage (FR-22)."""
    route = "jobs:list"
    fingerprint = f"stage={stage or ''}"
    secret = settings.secret_key.get_secret_value()
    stmt = select(Job).where(Job.tenant_id == ctx.tenant_id)
    if stage is not None:
        stmt = stmt.where(Job.stage == stage)
    if cursor:
        last_dt, last_id = decode_cursor(
            cursor,
            secret=secret,
            expected_tenant_id=ctx.tenant_id,
            expected_route=route,
            expected_filter_fingerprint=fingerprint,
        )
        stmt = stmt.where(
            or_(Job.created_at < last_dt, and_(Job.created_at == last_dt, Job.id < last_id))
        )
    rows = list(
        db.scalars(stmt.order_by(Job.created_at.desc(), Job.id.desc()).limit(limit + 1)).all()
    )
    items = rows[:limit]
    has_more = len(rows) > limit
    next_cursor = None
    if has_more and items:
        next_cursor = encode_cursor(
            secret=secret,
            tenant_id=ctx.tenant_id,
            route=route,
            created_at=items[-1].created_at,
            item_id=items[-1].id,
            filter_fingerprint=fingerprint,
        )
    return CursorPage(
        items=[JobOut.model_validate(j) for j in items],
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job_status(
    job_id: uuid.UUID,
    ctx: TenantContext = Depends(require_roles(*_READ_ROLES)),
    db: Session = Depends(get_db),
) -> JobOut:
    """Return tenant-scoped workflow job state."""
    job = db.scalar(select(Job).where(Job.tenant_id == ctx.tenant_id, Job.id == job_id))
    if job is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="JOB_NOT_FOUND",
            title="Job not found",
            detail="No matching workflow job exists in this workspace.",
        )
    return JobOut.model_validate(job)


@router.post("/jobs/{job_id}/retry", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def retry_job(
    job_id: uuid.UUID,
    ctx: TenantContext = Depends(require_roles("coordinator", "manager", "tenant_admin")),
    db: Session = Depends(get_db),
) -> JobOut:
    """Re-enqueue a failed or dead-lettered job after operator inspection (FR-22)."""
    job = retry_dead_letter_job(db, ctx=ctx, job_id=job_id)
    db.commit()
    db.refresh(job)
    return JobOut.model_validate(job)
