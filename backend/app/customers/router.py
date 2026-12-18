"""Tenant-isolated customer management service and FastAPI routes."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.dependencies import TenantContext, get_db, get_settings_dep, require_roles
from app.core.config import Settings
from app.core.database import lock_until_transaction_ends
from app.core.errors import AppProblemError
from app.core.idempotency import IdempotencyKey, run_idempotent_create
from app.core.pagination import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    CursorPage,
    decode_cursor,
    encode_cursor,
)
from app.customers.models import Customer
from app.customers.schemas import CustomerCreateIn, CustomerOut

router = APIRouter(tags=["customers"])

_READ_ROLES = ("coordinator", "pricing_officer", "reviewer", "manager")
_WRITE_ROLES = ("coordinator", "manager")


def _serialize_customer(row: Customer) -> CustomerOut:
    return CustomerOut(
        id=row.id,
        name=row.name,
        external_ref=row.external_ref,
        contact_email=row.contact_email,
        contact_name=row.contact_name,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
        version=row.version,
    )


def create_customer(
    db: Session,
    *,
    ctx: TenantContext,
    payload: CustomerCreateIn,
    correlation_id: str | None = None,
) -> CustomerOut:
    # One at a time per reference, so copies sent together get the clear answer below.
    lock_until_transaction_ends(db, "customer", str(ctx.tenant_id), payload.external_ref)
    existing = db.scalar(
        select(Customer).where(
            Customer.tenant_id == ctx.tenant_id,
            Customer.external_ref == payload.external_ref,
        )
    )
    if existing is not None:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="CUSTOMER_EXT_REF_EXISTS",
            title="Duplicate customer reference",
            detail=f"Customer external_ref '{payload.external_ref}' already exists in tenant.",
        )
    row = Customer(
        tenant_id=ctx.tenant_id,
        name=payload.name,
        external_ref=payload.external_ref,
        contact_email=str(payload.contact_email),
        contact_name=payload.contact_name,
        status="active",
        version=1,
    )
    db.add(row)
    db.flush()
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="customer.created",
        resource_type="customer",
        resource_id=str(row.id),
        policy_result="allowed",
        delta={"external_ref": row.external_ref},
        correlation_id=correlation_id,
    )
    db.commit()
    return _serialize_customer(row)


def list_customers(
    db: Session,
    *,
    ctx: TenantContext,
    settings: Settings,
    cursor: str | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
) -> CursorPage[CustomerOut]:
    page_size = max(1, min(limit, MAX_PAGE_LIMIT))
    route = "customers:list"
    stmt = select(Customer).where(Customer.tenant_id == ctx.tenant_id)
    if cursor:
        last_dt, last_id = decode_cursor(
            cursor,
            secret=settings.secret_key.get_secret_value(),
            expected_tenant_id=ctx.tenant_id,
            expected_route=route,
        )
        stmt = stmt.where(
            or_(
                Customer.created_at < last_dt,
                and_(Customer.created_at == last_dt, Customer.id < last_id),
            )
        )
    stmt = stmt.order_by(Customer.created_at.desc(), Customer.id.desc()).limit(page_size + 1)
    rows = list(db.scalars(stmt).all())
    has_more = len(rows) > page_size
    items = rows[:page_size]
    next_cursor = None
    if has_more and items:
        tail = items[-1]
        next_cursor = encode_cursor(
            secret=settings.secret_key.get_secret_value(),
            tenant_id=ctx.tenant_id,
            route=route,
            created_at=tail.created_at,
            item_id=tail.id,
        )
    return CursorPage(
        items=[_serialize_customer(r) for r in items],
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.post("/customers", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
def create_customer_endpoint(
    payload: CustomerCreateIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: IdempotencyKey = None,
) -> CustomerOut:
    """Create a tenant-scoped customer master record."""
    trace_id = getattr(request.state, "trace_id", None)
    return run_idempotent_create(
        db,
        tenant_id=ctx.tenant_id,
        actor_id=ctx.user.id,
        route="POST:/api/v1/customers",
        idempotency_key=idempotency_key,
        payload=payload,
        response_status=status.HTTP_201_CREATED,
        create=lambda: create_customer(db, ctx=ctx, payload=payload, correlation_id=trace_id),
        load=lambda customer_id: get_customer_endpoint(customer_id, ctx, db),
    )


@router.get("/customers", response_model=CursorPage[CustomerOut])
def list_customers_endpoint(
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
) -> CursorPage[CustomerOut]:
    """List tenant customers with signed cursor pagination."""
    return list_customers(db, ctx=ctx, settings=settings, cursor=cursor, limit=limit)


@router.get("/customers/{customer_id}", response_model=CustomerOut)
def get_customer_endpoint(
    customer_id: uuid.UUID,
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerOut:
    """Return single tenant-scoped customer."""
    row = db.scalar(
        select(Customer).where(Customer.tenant_id == ctx.tenant_id, Customer.id == customer_id)
    )
    if row is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="CUSTOMER_NOT_FOUND",
            title="Customer not found",
            detail="No customer exists in the active tenant with that identifier.",
        )
    return _serialize_customer(row)
