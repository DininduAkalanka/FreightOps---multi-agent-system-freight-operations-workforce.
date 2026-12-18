"""Operational exception routes: create, list, assign, resolve, reopen (FR-18, TC-17)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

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
from app.exceptions.models import ExceptionRecord
from app.exceptions.schemas import (
    ExceptionAssigneeOut,
    ExceptionAssignIn,
    ExceptionCreateIn,
    ExceptionOut,
    ExceptionReopenIn,
    ExceptionResolveIn,
)
from app.organizations.models import Membership, User

router = APIRouter(tags=["exceptions"])

_READ_ROLES = ("coordinator", "pricing_officer", "reviewer", "manager")
_WRITE_ROLES = ("coordinator", "pricing_officer", "reviewer", "manager")
_MAX_ASSIGNEES = 200


def _serialize_exception(row: ExceptionRecord) -> ExceptionOut:
    return ExceptionOut(
        id=row.id,
        linked_type=row.linked_type,
        linked_id=row.linked_id,
        kind=row.kind,
        severity=row.severity,
        state=row.state,
        assigned_to_user_id=row.assigned_to_user_id,
        summary=row.summary,
        evidence_json=dict(row.evidence_json or {}),
        history_json=list(row.history_json or []),
        resolution_reason=row.resolution_reason,
        resolved_by_user_id=row.resolved_by_user_id,
        resolved_at=row.resolved_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        version=row.version,
    )


def open_exception_record(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    actor_kind: str,
    actor_id: str,
    linked_type: str,
    linked_id: uuid.UUID,
    kind: str,
    severity: str,
    summary: str,
    evidence_json: dict[str, Any],
    correlation_id: str | None = None,
) -> ExceptionRecord:
    """Create an exception with initial append-only history event (without committing)."""
    now = datetime.now(tz=UTC)
    row = ExceptionRecord(
        tenant_id=tenant_id,
        linked_type=linked_type,
        linked_id=linked_id,
        kind=kind,
        severity=severity,
        state="open",
        summary=summary[:500],
        evidence_json=dict(evidence_json),
        history_json=[
            {
                "action": "opened",
                "actor_id": actor_id,
                "at": now.isoformat(),
                "summary": summary[:500],
            }
        ],
        version=1,
    )
    db.add(row)
    db.flush()
    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_kind=actor_kind,
        actor_id=actor_id,
        action="exception.opened",
        resource_type="exception",
        resource_id=str(row.id),
        policy_result="allowed",
        delta={"kind": kind, "linked_type": linked_type, "linked_id": str(linked_id)},
        correlation_id=correlation_id,
    )
    return row


def _load_exception_or_404(
    db: Session, *, tenant_id: uuid.UUID, exception_id: uuid.UUID, for_update: bool = False
) -> ExceptionRecord:
    stmt = select(ExceptionRecord).where(
        ExceptionRecord.tenant_id == tenant_id, ExceptionRecord.id == exception_id
    )
    if for_update:
        # Without the lock, two people changing the same version would both pass the check.
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    row = db.scalar(stmt)
    if row is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="EXCEPTION_NOT_FOUND",
            title="Exception not found",
            detail="No exception exists in active tenant with that identifier.",
        )
    return row


def _resolution_evidence(row: ExceptionRecord, supplied: dict[str, Any]) -> dict[str, Any]:
    """Validate a document mismatch decision against the stored evidence (UC-03).

    The confirmed value is copied from the recorded evidence, never from the request, so the
    history cannot claim a value that no compared document contains.
    """
    if row.kind != "document_mismatch" or "decision" not in supplied:
        return dict(supplied)
    evidence = row.evidence_json or {}
    values = evidence.get("values")
    decision = supplied["decision"]
    base = {"decision": decision, "field_name": evidence.get("field_name")}
    if decision == "not_comparable" and set(supplied) == {"decision"}:
        return base
    document_id = supplied.get("document_id")
    if (
        decision == "confirm_value"
        and set(supplied) == {"decision", "document_id"}
        and isinstance(values, dict)
        and isinstance(document_id, str)
        and document_id in values
    ):
        return {**base, "document_id": document_id, "value": values[document_id]}
    raise AppProblemError(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        code="INVALID_RESOLUTION_EVIDENCE",
        title="Invalid mismatch decision",
        detail="Confirm the value from one of the compared documents, or mark not comparable.",
        errors=[FieldErrorDetail(field="resolution_evidence", reason="invalid_decision")],
    )


@router.post("/exceptions", response_model=ExceptionOut, status_code=status.HTTP_201_CREATED)
def create_exception_endpoint(
    payload: ExceptionCreateIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: IdempotencyKey = None,
) -> ExceptionOut:
    """Open an operational exception preserving evidence."""
    trace_id = getattr(request.state, "trace_id", None)

    def create() -> ExceptionOut:
        row = open_exception_record(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="user",
            actor_id=str(ctx.user.id),
            linked_type=payload.linked_type,
            linked_id=payload.linked_id,
            kind=payload.kind,
            severity=payload.severity,
            summary=payload.summary,
            evidence_json=payload.evidence_json,
            correlation_id=trace_id,
        )
        db.commit()
        return _serialize_exception(row)

    return run_idempotent_create(
        db,
        tenant_id=ctx.tenant_id,
        actor_id=ctx.user.id,
        route="POST:/api/v1/exceptions",
        idempotency_key=idempotency_key,
        payload=payload,
        response_status=status.HTTP_201_CREATED,
        create=create,
        load=lambda exception_id: get_exception_endpoint(exception_id, ctx, db),
    )


@router.get("/exceptions", response_model=CursorPage[ExceptionOut])
def list_exceptions_endpoint(
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    state: str | None = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
) -> CursorPage[ExceptionOut]:
    """List tenant operational exceptions with signed cursor pagination."""
    page_size = max(1, min(limit, MAX_PAGE_LIMIT))
    route = "exceptions:list"
    filter_fp = state or ""
    stmt = select(ExceptionRecord).where(ExceptionRecord.tenant_id == ctx.tenant_id)
    if state:
        stmt = stmt.where(ExceptionRecord.state == state)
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
                ExceptionRecord.created_at < last_dt,
                and_(ExceptionRecord.created_at == last_dt, ExceptionRecord.id < last_id),
            )
        )
    stmt = stmt.order_by(ExceptionRecord.created_at.desc(), ExceptionRecord.id.desc()).limit(
        page_size + 1
    )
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
    return CursorPage(
        items=[_serialize_exception(r) for r in items],
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.get("/exceptions/assignees", response_model=list[ExceptionAssigneeOut])
def list_exception_assignees_endpoint(
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> list[ExceptionAssigneeOut]:
    """List active members who can handle exceptions, without their contact details."""
    rows = db.execute(
        select(User.id, User.display_name, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .where(
            Membership.tenant_id == ctx.tenant_id,
            Membership.status == "active",
            Membership.role.in_(_WRITE_ROLES),
            User.status == "active",
        )
        .order_by(User.display_name.asc(), User.id.asc())
        .limit(_MAX_ASSIGNEES)
    ).all()
    return [
        ExceptionAssigneeOut(user_id=user_id, display_name=display_name, role=role)
        for user_id, display_name, role in rows
    ]


@router.get("/exceptions/{exception_id}", response_model=ExceptionOut)
def get_exception_endpoint(
    exception_id: uuid.UUID,
    ctx: Annotated[TenantContext, Depends(require_roles(*_READ_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> ExceptionOut:
    """Return single exception with full transition history."""
    return _serialize_exception(
        _load_exception_or_404(db, tenant_id=ctx.tenant_id, exception_id=exception_id)
    )


@router.post("/exceptions/{exception_id}/assign", response_model=ExceptionOut)
def assign_exception_endpoint(
    exception_id: uuid.UUID,
    payload: ExceptionAssignIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> ExceptionOut:
    """Assign exception to an active member of the same tenant."""
    row = _load_exception_or_404(
        db, tenant_id=ctx.tenant_id, exception_id=exception_id, for_update=True
    )
    if row.version != payload.expected_version:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="EXCEPTION_VERSION_CONFLICT",
            title="Stale exception version",
            detail=f"Expected version {payload.expected_version}, current is {row.version}.",
        )
    if row.state == "resolved":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="EXCEPTION_ALREADY_RESOLVED",
            title="Exception already resolved",
            detail="Reopen the exception before assigning it.",
        )
    if row.assigned_to_user_id == payload.assigned_to_user_id:
        return _serialize_exception(row)
    mem = db.scalar(
        select(Membership).where(
            Membership.tenant_id == ctx.tenant_id,
            Membership.user_id == payload.assigned_to_user_id,
            Membership.status == "active",
        )
    )
    if mem is None:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="ASSIGNEE_NOT_ACTIVE_MEMBER",
            title="Invalid assignee",
            detail="Assignee must hold an active membership in the current tenant.",
        )
    if mem.role not in _WRITE_ROLES:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="ASSIGNEE_ROLE_NOT_PERMITTED",
            title="Invalid assignee",
            detail="This member's role cannot work on exceptions.",
        )

    now = datetime.now(tz=UTC)
    row.assigned_to_user_id = payload.assigned_to_user_id
    history = list(row.history_json or [])
    history.append(
        {
            "action": "assigned",
            "actor_id": str(ctx.user.id),
            "assigned_to": str(payload.assigned_to_user_id),
            "at": now.isoformat(),
        }
    )
    row.history_json = history
    row.version += 1
    row.updated_at = now
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="exception.assigned",
        resource_type="exception",
        resource_id=str(row.id),
        policy_result="allowed",
        delta={"assigned_to_user_id": str(payload.assigned_to_user_id)},
        correlation_id=getattr(request.state, "trace_id", None),
    )
    db.commit()
    return _serialize_exception(row)


@router.post("/exceptions/{exception_id}/resolve", response_model=ExceptionOut)
def resolve_exception_endpoint(
    exception_id: uuid.UUID,
    payload: ExceptionResolveIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> ExceptionOut:
    """Resolve an open/reopened exception preserving original evidence and history."""
    row = _load_exception_or_404(
        db, tenant_id=ctx.tenant_id, exception_id=exception_id, for_update=True
    )
    if row.version != payload.expected_version:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="EXCEPTION_VERSION_CONFLICT",
            title="Stale exception version",
            detail=f"Expected version {payload.expected_version}, current is {row.version}.",
        )
    if row.state == "resolved":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="EXCEPTION_ALREADY_RESOLVED",
            title="Exception already resolved",
            detail="Reopen the exception before recording another resolution.",
        )

    if (
        row.assigned_to_user_id is not None
        and row.assigned_to_user_id != ctx.user.id
        and ctx.membership.role != "manager"
    ):
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="EXCEPTION_ASSIGNED_TO_ANOTHER",
            title="Assigned to another member",
            detail="Only the assigned member or a manager can resolve this exception.",
        )

    resolution_evidence = _resolution_evidence(row, payload.resolution_evidence)
    now = datetime.now(tz=UTC)
    row.state = "resolved"
    row.resolution_reason = payload.resolution_reason
    row.resolved_by_user_id = ctx.user.id
    row.resolved_at = now
    history = list(row.history_json or [])
    history.append(
        {
            "action": "resolved",
            "actor_id": str(ctx.user.id),
            "at": now.isoformat(),
            "reason": payload.resolution_reason,
            "evidence": resolution_evidence,
        }
    )
    row.history_json = history
    row.version += 1
    row.updated_at = now
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="exception.resolved",
        resource_type="exception",
        resource_id=str(row.id),
        policy_result="allowed",
        delta={"reason": payload.resolution_reason},
        correlation_id=getattr(request.state, "trace_id", None),
    )
    db.commit()
    return _serialize_exception(row)


@router.post("/exceptions/{exception_id}/reopen", response_model=ExceptionOut)
def reopen_exception_endpoint(
    exception_id: uuid.UUID,
    payload: ExceptionReopenIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_roles(*_WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> ExceptionOut:
    """Reopen a resolved exception on new evidence without deleting original evidence."""
    row = _load_exception_or_404(
        db, tenant_id=ctx.tenant_id, exception_id=exception_id, for_update=True
    )
    if row.version != payload.expected_version:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="EXCEPTION_VERSION_CONFLICT",
            title="Stale exception version",
            detail=f"Expected version {payload.expected_version}, current is {row.version}.",
        )
    if row.state != "resolved":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="EXCEPTION_NOT_RESOLVED",
            title="Exception is not resolved",
            detail=f"Cannot reopen exception in state '{row.state}'.",
        )

    now = datetime.now(tz=UTC)
    row.state = "reopened"
    history = list(row.history_json or [])
    history.append(
        {
            "action": "reopened",
            "actor_id": str(ctx.user.id),
            "at": now.isoformat(),
            "reason": payload.reason,
            "new_evidence": dict(payload.new_evidence),
        }
    )
    row.history_json = history
    row.version += 1
    row.updated_at = now
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="exception.reopened",
        resource_type="exception",
        resource_id=str(row.id),
        policy_result="allowed",
        delta={"reason": payload.reason},
        correlation_id=getattr(request.state, "trace_id", None),
    )
    db.commit()
    return _serialize_exception(row)
