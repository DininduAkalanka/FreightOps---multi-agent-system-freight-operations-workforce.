"""Manual shipment lifecycle service & API routes with optimistic locking (TC-16)."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.audit.models import AuditEvent
from app.audit.service import record_audit_event
from app.auth.dependencies import TenantContext, get_db, get_settings_dep, require_roles
from app.core.config import Settings
from app.core.errors import AppProblemError, FieldErrorDetail
from app.core.idempotency import IdempotencyKey, run_idempotent_create
from app.core.pagination import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    CursorPage,
    decode_cursor,
    encode_cursor,
)
from app.customers.models import Customer
from app.documents.models import Document
from app.quotations.models import Quote
from app.shipments.models import Shipment
from app.shipments.schemas import (
    ShipmentCreateIn,
    ShipmentHistoryOut,
    ShipmentMilestoneOut,
    ShipmentOut,
    ShipmentUpdateIn,
)

router = APIRouter(tags=["shipments"])

_READ_ROLES = ("coordinator", "pricing_officer", "reviewer", "manager")
_WRITE_ROLES = ("coordinator", "manager")

# Manual lifecycle graph from domain-workflows.md (no automatic external carrier booking).
_ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "planned": {"booked", "cancelled"},
    "booked": {"in_transit", "cancelled"},
    "in_transit": {"arrived", "cancelled"},
    "arrived": {"delivered"},
    "delivered": {"closed"},
    "closed": set(),
    "cancelled": set(),
}


def _serialize_shipment(
    db: Session, row: Shipment, *, doc_ids: list[uuid.UUID] | None = None
) -> ShipmentOut:
    if doc_ids is None:
        doc_ids = list(
            db.scalars(
                select(Document.id).where(
                    Document.tenant_id == row.tenant_id,
                    Document.shipment_id == row.id,
                )
            ).all()
        )
    return ShipmentOut(
        id=row.id,
        customer_id=row.customer_id,
        quote_id=row.quote_id,
        external_ref=row.external_ref,
        mode=row.mode,
        origin_code=row.origin_code,
        destination_code=row.destination_code,
        status=row.status,
        current_eta=row.current_eta,
        owner_user_id=row.owner_user_id,
        cancellation_reason=row.cancellation_reason,
        linked_document_ids=doc_ids,
        created_at=row.created_at,
        updated_at=row.updated_at,
        version=row.version,
    )


def create_shipment(
    db: Session,
    *,
    ctx: TenantContext,
    payload: ShipmentCreateIn,
    correlation_id: str | None = None,
) -> ShipmentOut:
    cust = db.scalar(
        select(Customer).where(
            Customer.tenant_id == ctx.tenant_id, Customer.id == payload.customer_id
        )
    )
    if cust is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="CUSTOMER_NOT_FOUND",
            title="Customer not found",
            detail="Linked customer does not exist in active tenant.",
        )

    if payload.quote_id is not None:
        q = db.scalar(
            select(Quote).where(Quote.tenant_id == ctx.tenant_id, Quote.id == payload.quote_id)
        )
        if q is None:
            raise AppProblemError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="QUOTE_NOT_FOUND",
                title="Quote not found",
                detail="Linked quote does not exist in active tenant.",
            )

    row = Shipment(
        tenant_id=ctx.tenant_id,
        customer_id=payload.customer_id,
        quote_id=payload.quote_id,
        external_ref=payload.external_ref,
        mode=payload.mode,
        origin_code=payload.origin_code.upper(),
        destination_code=payload.destination_code.upper(),
        status="planned",
        current_eta=payload.current_eta,
        owner_user_id=ctx.user.id,
        version=1,
    )
    db.add(row)
    db.flush()
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="shipment.created",
        resource_type="shipment",
        resource_id=str(row.id),
        policy_result="allowed",
        delta={"external_ref": row.external_ref, "status": row.status},
        correlation_id=correlation_id,
    )
    db.commit()
    return _serialize_shipment(db, row)


def update_shipment(
    db: Session,
    *,
    ctx: TenantContext,
    shipment_id: uuid.UUID,
    payload: ShipmentUpdateIn,
    if_match_version: int | None = None,
    correlation_id: str | None = None,
) -> ShipmentOut:
    # Locked so two changes cannot both pass the version check.
    row = db.scalar(
        select(Shipment)
        .where(Shipment.tenant_id == ctx.tenant_id, Shipment.id == shipment_id)
        .with_for_update()
    )
    if row is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="SHIPMENT_NOT_FOUND",
            title="Shipment not found",
            detail="No shipment exists in active tenant with that identifier.",
        )

    if if_match_version is not None and if_match_version != payload.expected_version:
        raise AppProblemError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="VERSION_HEADER_MISMATCH",
            title="Conflicting version precondition",
            detail="If-Match header differs from expected_version.",
        )

    if row.version != payload.expected_version:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="SHIPMENT_VERSION_CONFLICT",
            title="Stale shipment version",
            detail=(
                f"Expected version {payload.expected_version}, "
                f"current version is {row.version}."
            ),
        )

    old_status = row.status
    if payload.status is not None and payload.status != row.status:
        if payload.status not in _ALLOWED_TRANSITIONS.get(row.status, set()):
            raise AppProblemError(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="INVALID_SHIPMENT_TRANSITION",
                title="Invalid manual shipment transition",
                detail=f"Cannot transition shipment from '{row.status}' to '{payload.status}'.",
                errors=[FieldErrorDetail(field="status", reason="invalid_transition")],
            )
        if payload.status == "cancelled" and not payload.cancellation_reason:
            raise AppProblemError(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="CANCELLATION_REASON_REQUIRED",
                title="Cancellation reason required",
                detail="Provide cancellation_reason when cancelling a shipment.",
                errors=[FieldErrorDetail(field="cancellation_reason", reason="required")],
            )
        row.status = payload.status
        if payload.cancellation_reason:
            row.cancellation_reason = payload.cancellation_reason

    if "current_eta" in payload.model_fields_set:
        row.current_eta = payload.current_eta

    row.version += 1
    row.updated_at = datetime.now(tz=UTC)

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="shipment.updated",
        resource_type="shipment",
        resource_id=str(row.id),
        policy_result="allowed",
        delta={"from_status": old_status, "to_status": row.status, "version": row.version},
        correlation_id=correlation_id,
    )
    db.commit()
    return _serialize_shipment(db, row)


@router.post("/shipments", response_model=ShipmentOut, status_code=status.HTTP_201_CREATED)
def create_shipment_endpoint(
    payload: ShipmentCreateIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: IdempotencyKey = None,
) -> ShipmentOut:
    """Create a manual shipment record (no carrier API booking in P0)."""
    trace_id = getattr(request.state, "trace_id", None)
    return run_idempotent_create(
        db,
        tenant_id=ctx.tenant_id,
        actor_id=ctx.user.id,
        route="POST:/api/v1/shipments",
        idempotency_key=idempotency_key,
        payload=payload,
        response_model=ShipmentOut,
        response_status=status.HTTP_201_CREATED,
        create=lambda: create_shipment(db, ctx=ctx, payload=payload, correlation_id=trace_id),
    )


@router.get("/shipments", response_model=CursorPage[ShipmentOut])
def list_shipments_endpoint(
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
) -> CursorPage[ShipmentOut]:
    """List tenant shipments with signed cursor pagination."""
    page_size = max(1, min(limit, MAX_PAGE_LIMIT))
    route = "shipments:list"
    filter_fp = status_filter or ""
    stmt = select(Shipment).where(Shipment.tenant_id == ctx.tenant_id)
    if status_filter:
        stmt = stmt.where(Shipment.status == status_filter)
    if cursor:
        last_dt, last_id = decode_cursor(
            cursor,
            secret=settings.secret_key.get_secret_value(),
            expected_tenant_id=ctx.tenant_id,
            expected_route=route,
            expected_filter_fingerprint=filter_fp,
        )
        stmt = stmt.where(
            or_(
                Shipment.created_at < last_dt,
                and_(Shipment.created_at == last_dt, Shipment.id < last_id),
            )
        )
    stmt = stmt.order_by(Shipment.created_at.desc(), Shipment.id.desc()).limit(page_size + 1)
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
            filter_fingerprint=filter_fp,
        )
    docs_by_ship: dict[uuid.UUID, list[uuid.UUID]] = {}
    if items:
        ship_ids = [r.id for r in items]
        doc_rows = db.execute(
            select(Document.shipment_id, Document.id).where(
                Document.tenant_id == ctx.tenant_id,
                Document.shipment_id.in_(ship_ids),
            )
        ).all()
        for s_id, d_id in doc_rows:
            if s_id is not None:
                docs_by_ship.setdefault(s_id, []).append(d_id)
    return CursorPage(
        items=[
            _serialize_shipment(db, r, doc_ids=docs_by_ship.get(r.id, [])) for r in items
        ],
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.get("/shipments/{shipment_id}", response_model=ShipmentOut)
def get_shipment_endpoint(
    shipment_id: uuid.UUID,
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> ShipmentOut:
    """Return single tenant-scoped shipment."""
    row = db.scalar(
        select(Shipment).where(Shipment.tenant_id == ctx.tenant_id, Shipment.id == shipment_id)
    )
    if row is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="SHIPMENT_NOT_FOUND",
            title="Shipment not found",
            detail="No shipment exists in active tenant with that identifier.",
        )
    return _serialize_shipment(db, row)


@router.patch("/shipments/{shipment_id}", response_model=ShipmentOut)
def update_shipment_endpoint(
    shipment_id: uuid.UUID,
    payload: ShipmentUpdateIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> ShipmentOut:
    """Apply manual state transition or ETA update with optimistic concurrency."""
    if_match_ver: int | None = None
    if if_match and if_match.strip():
        cleaned = if_match.strip().removeprefix("W/").strip().strip('"')
        try:
            if_match_ver = int(cleaned)
        except ValueError as exc:
            raise AppProblemError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_IF_MATCH_HEADER",
                title="Invalid If-Match header",
                detail="If-Match must be a positive integer.",
            ) from exc
    return update_shipment(
        db,
        ctx=ctx,
        shipment_id=shipment_id,
        payload=payload,
        if_match_version=if_match_ver,
        correlation_id=getattr(request.state, "trace_id", None),
    )


_MAX_HISTORY_EVENTS = 500
_STATUS_VALUE = re.compile(r"^[a-z_]{1,32}$")
_MILESTONE_ACTIONS: dict[str, Literal["created", "updated"]] = {
    "shipment.created": "created",
    "shipment.updated": "updated",
}


def _safe_status(value: Any) -> str | None:
    return value if isinstance(value, str) and _STATUS_VALUE.fullmatch(value) else None


def _safe_version(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _safe_user_id(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def project_shipment_milestone(event: AuditEvent) -> ShipmentMilestoneOut:
    """Map one audit event to an allowlisted milestone; other delta keys are never exposed."""
    kind = _MILESTONE_ACTIONS[event.action]
    delta = event.redacted_delta if isinstance(event.redacted_delta, dict) else {}
    from_status: str | None
    to_status: str | None
    version: int | None
    if kind == "created":
        from_status, to_status, version = None, _safe_status(delta.get("status")), 1
    else:
        from_status = _safe_status(delta.get("from_status"))
        to_status = _safe_status(delta.get("to_status"))
        version = _safe_version(delta.get("version"))
    return ShipmentMilestoneOut(
        event=kind,
        from_status=from_status,
        to_status=to_status,
        version=version,
        actor_user_id=_safe_user_id(event.actor_id) if event.actor_kind == "user" else None,
        recorded_at=event.created_at,
    )


@router.get("/shipments/{shipment_id}/history", response_model=ShipmentHistoryOut)
def get_shipment_history_endpoint(
    shipment_id: uuid.UUID,
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> ShipmentHistoryOut:
    """Return manual milestone history (oldest first) from the tenant's append-only audit trail."""
    exists = db.scalar(
        select(Shipment.id).where(Shipment.tenant_id == ctx.tenant_id, Shipment.id == shipment_id)
    )
    if exists is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="SHIPMENT_NOT_FOUND",
            title="Shipment not found",
            detail="No shipment exists in active tenant with that identifier.",
        )
    events = db.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.tenant_id == ctx.tenant_id,
            AuditEvent.resource_type == "shipment",
            AuditEvent.resource_id == str(shipment_id),
            AuditEvent.action.in_(tuple(_MILESTONE_ACTIONS)),
        )
        .order_by(AuditEvent.created_at.asc(), AuditEvent.id.asc())
        .limit(_MAX_HISTORY_EVENTS + 1)
    ).all()
    return ShipmentHistoryOut(
        shipment_id=shipment_id,
        milestones=[project_shipment_milestone(e) for e in events[:_MAX_HISTORY_EVENTS]],
        truncated=len(events) > _MAX_HISTORY_EVENTS,
    )
