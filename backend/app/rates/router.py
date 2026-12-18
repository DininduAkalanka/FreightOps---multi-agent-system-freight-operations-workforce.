"""Tenant-isolated FastAPI routes for approved pricing rules, rate imports, and publishing."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    TenantContext,
    get_db,
    get_settings_dep,
    require_roles,
    require_sensitive_roles,
)
from app.core.config import Settings
from app.core.idempotency import IdempotencyKey, run_idempotent_create
from app.core.pagination import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT, CursorPage
from app.rates.schemas import (
    PricingRuleCreateIn,
    PricingRuleOut,
    RateCsvImportIn,
    RateVersionOut,
    RateVersionPublishIn,
    RateVersionSummaryOut,
)
from app.rates.service import (
    approve_pricing_rule,
    create_pricing_rule,
    get_rate_version_detail,
    import_rate_csv,
    list_pricing_rules,
    list_rate_versions,
    publish_rate_version,
)

router = APIRouter(tags=["rates"])

_READ_ROLES = ("coordinator", "pricing_officer", "reviewer", "manager")
_PRICING_ROLES = ("pricing_officer", "manager")
_PUBLISH_ROLES = ("reviewer", "manager")


@router.post(
    "/pricing-rules",
    response_model=PricingRuleOut,
    status_code=status.HTTP_201_CREATED,
)
def create_pricing_rule_endpoint(
    payload: PricingRuleCreateIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_PRICING_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> PricingRuleOut:
    """Propose a draft pricing/volumetric/FX rule for someone else to approve."""
    trace_id = getattr(request.state, "trace_id", None)
    return create_pricing_rule(db, ctx=ctx, payload=payload, correlation_id=trace_id)


@router.post("/pricing-rules/{rule_id}/approve", response_model=PricingRuleOut)
def approve_pricing_rule_endpoint(
    rule_id: uuid.UUID,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_sensitive_roles(*_PUBLISH_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> PricingRuleOut:
    """Approve a draft pricing rule; its creator cannot (SEC-08)."""
    trace_id = getattr(request.state, "trace_id", None)
    return approve_pricing_rule(db, ctx=ctx, rule_id=rule_id, correlation_id=trace_id)


@router.get("/pricing-rules", response_model=list[PricingRuleOut])
def list_pricing_rules_endpoint(
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> list[PricingRuleOut]:
    """List tenant-scoped pricing rules."""
    return list_pricing_rules(db, tenant_id=ctx.tenant_id)


@router.post(
    "/rate-imports",
    response_model=RateVersionOut,
    status_code=status.HTTP_201_CREATED,
)
def import_rate_csv_endpoint(
    payload: RateCsvImportIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_PRICING_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: IdempotencyKey = None,
) -> RateVersionOut:
    """Validate rate CSV rows and persist draft RateVersion atomically."""
    trace_id = getattr(request.state, "trace_id", None)
    return run_idempotent_create(
        db,
        tenant_id=ctx.tenant_id,
        actor_id=ctx.user.id,
        route="POST:/api/v1/rate-imports",
        idempotency_key=idempotency_key,
        payload=payload,
        response_status=status.HTTP_201_CREATED,
        create=lambda: import_rate_csv(db, ctx=ctx, payload=payload, correlation_id=trace_id),
        load=lambda rate_version_id: get_rate_version_detail(
            db, tenant_id=ctx.tenant_id, rate_version_id=rate_version_id
        ),
    )


@router.get("/rate-versions", response_model=CursorPage[RateVersionSummaryOut])
def list_rate_versions_endpoint(
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
) -> CursorPage[RateVersionSummaryOut]:
    """List tenant rate versions with signed cursor pagination."""
    return list_rate_versions(
        db,
        ctx=ctx,
        settings=settings,
        status_filter=status_filter,
        cursor=cursor,
        limit=limit,
    )


@router.get("/rate-versions/{rate_version_id}", response_model=RateVersionOut)
def get_rate_version_endpoint(
    rate_version_id: uuid.UUID,
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> RateVersionOut:
    """Return full details and normalized rows for a tenant rate version."""
    return get_rate_version_detail(
        db, tenant_id=ctx.tenant_id, rate_version_id=rate_version_id
    )


@router.post("/rate-versions/{rate_version_id}/publish", response_model=RateVersionOut)
def publish_rate_version_endpoint(
    rate_version_id: uuid.UUID,
    payload: RateVersionPublishIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_PUBLISH_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> RateVersionOut:
    """Publish draft RateVersion; enforces distinct reviewer (no self-approval)."""
    trace_id = getattr(request.state, "trace_id", None)
    return publish_rate_version(
        db,
        ctx=ctx,
        rate_version_id=rate_version_id,
        payload=payload,
        correlation_id=trace_id,
    )
