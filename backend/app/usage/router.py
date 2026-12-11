"""Tenant-isolated FastAPI routes for AI usage metering, quotas, and analytics."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    TenantContext,
    get_db,
    require_roles,
    require_sensitive_roles,
)
from app.usage.schemas import DashboardMetricsOut, QuotaUpdateIn, UsageSummaryOut
from app.usage.service import compute_dashboard_metrics, get_usage_summary, update_tenant_quota

router = APIRouter(tags=["usage"])

_METRICS_ROLES = ("tenant_admin", "coordinator", "pricing_officer", "reviewer", "manager")
_QUOTA_ADMIN_ROLES = ("tenant_admin", "manager")


@router.get("/usage", response_model=UsageSummaryOut)
def get_usage_endpoint(
    ctx: Annotated[TenantContext, Depends(require_roles(*_METRICS_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> UsageSummaryOut:
    """Return monthly usage events and quota remaining for the active tenant."""
    return get_usage_summary(db, tenant_id=ctx.tenant_id)


@router.put("/usage/quota", response_model=UsageSummaryOut)
def update_quota_endpoint(
    payload: QuotaUpdateIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_sensitive_roles(*_QUOTA_ADMIN_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> UsageSummaryOut:
    """Configure monthly AI limit for active tenant (manual work unaffected)."""
    return update_tenant_quota(
        db,
        tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user.id,
        monthly_ai_limit=payload.monthly_ai_limit,
        correlation_id=getattr(request.state, "trace_id", None),
    )


@router.get("/metrics", response_model=DashboardMetricsOut)
def get_metrics_endpoint(
    ctx: Annotated[TenantContext, Depends(require_roles(*_METRICS_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> DashboardMetricsOut:
    """Return reproducible tenant-scoped operational analytics (zero invented savings)."""
    return compute_dashboard_metrics(db, tenant_id=ctx.tenant_id)
