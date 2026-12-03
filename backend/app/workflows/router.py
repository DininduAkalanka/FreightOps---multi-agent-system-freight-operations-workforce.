"""REST routes for workflow job inspection and safe operator replay."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import TenantContext, get_db, require_roles
from app.core.errors import AppProblemError
from app.workflows.models import Job
from app.workflows.schemas import JobOut
from app.workflows.service import retry_dead_letter_job

router = APIRouter(tags=["workflows"])


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job_status(
    job_id: uuid.UUID,
    ctx: TenantContext = Depends(
        require_roles("coordinator", "pricing_officer", "reviewer", "manager", "tenant_admin")
    ),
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
