"""MFA-protected tenant_admin routes for privacy export, deletion, and restore reconcile."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import TenantContext, get_db, require_roles, require_sensitive_roles
from app.core.errors import AppProblemError
from app.core.idempotency import IdempotencyKey, run_idempotent_create
from app.privacy.models import DeletionRequest, PrivacyExport
from app.privacy.schemas import (
    DeletionRequestCreateIn,
    DeletionRequestExecuteIn,
    DeletionRequestOut,
    PrivacyExportCreateIn,
    PrivacyExportOut,
    TombstoneReconcileOut,
)
from app.privacy.service import (
    _serialize_deletion,
    create_deletion_request,
    create_tenant_privacy_export,
    execute_deletion_request,
    reapply_deletion_tombstones,
)

router = APIRouter(tags=["privacy"])

_PRIVACY_ADMIN = ("tenant_admin",)


@router.post("/exports", response_model=PrivacyExportOut, status_code=status.HTTP_201_CREATED)
def create_privacy_export_endpoint(
    payload: PrivacyExportCreateIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_sensitive_roles(*_PRIVACY_ADMIN))],
    db: Annotated[Session, Depends(get_db)],
) -> PrivacyExportOut:
    """Export tenant-scoped business records (tenant_admin + MFA re-auth, FR-21)."""
    return create_tenant_privacy_export(
        db,
        ctx=ctx,
        payload=payload,
        correlation_id=getattr(request.state, "trace_id", None),
    )


@router.get("/exports", response_model=list[PrivacyExportOut])
def list_privacy_exports_endpoint(
    ctx: Annotated[TenantContext, Depends(require_roles(*_PRIVACY_ADMIN, require_mfa=True))],
    db: Annotated[Session, Depends(get_db)],
) -> list[PrivacyExportOut]:
    """List tenant privacy export receipts."""
    rows = list(
        db.scalars(
            select(PrivacyExport)
            .where(PrivacyExport.tenant_id == ctx.tenant_id)
            .order_by(PrivacyExport.created_at.desc())
            .limit(50)
        ).all()
    )
    return [
        PrivacyExportOut(
            id=r.id,
            status=r.status,
            record_counts=dict(r.record_counts_json or {}),
            bundle_sha256=r.bundle_sha256,
            expires_at=r.expires_at,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post(
    "/deletion-requests",
    response_model=DeletionRequestOut,
    status_code=status.HTTP_201_CREATED,
)
def create_deletion_request_endpoint(
    payload: DeletionRequestCreateIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_sensitive_roles(*_PRIVACY_ADMIN))],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: IdempotencyKey = None,
) -> DeletionRequestOut:
    """Create a deletion request honoring retention/legal holds."""
    return run_idempotent_create(
        db,
        tenant_id=ctx.tenant_id,
        actor_id=ctx.user.id,
        route="POST:/api/v1/deletion-requests",
        idempotency_key=idempotency_key,
        payload=payload,
        response_status=status.HTTP_201_CREATED,
        create=lambda: create_deletion_request(
            db,
            ctx=ctx,
            payload=payload,
            correlation_id=getattr(request.state, "trace_id", None),
        ),
        load=lambda request_id: _load_deletion_request(db, ctx, request_id),
    )


def _load_deletion_request(
    db: Session, ctx: TenantContext, request_id: uuid.UUID
) -> DeletionRequestOut:
    """Return one tenant deletion request as it is now (answers a retried create)."""
    row = db.scalar(
        select(DeletionRequest).where(
            DeletionRequest.tenant_id == ctx.tenant_id, DeletionRequest.id == request_id
        )
    )
    if row is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="DELETION_REQUEST_NOT_FOUND",
            title="Deletion request not found",
            detail="Requested deletion request does not exist in this tenant.",
        )
    return _serialize_deletion(row)


@router.get("/deletion-requests", response_model=list[DeletionRequestOut])
def list_deletion_requests_endpoint(
    ctx: Annotated[TenantContext, Depends(require_roles(*_PRIVACY_ADMIN, require_mfa=True))],
    db: Annotated[Session, Depends(get_db)],
) -> list[DeletionRequestOut]:
    """List tenant deletion requests."""
    rows = list(
        db.scalars(
            select(DeletionRequest)
            .where(DeletionRequest.tenant_id == ctx.tenant_id)
            .order_by(DeletionRequest.created_at.desc())
            .limit(50)
        ).all()
    )
    return [_serialize_deletion(r) for r in rows]


@router.post("/deletion-requests/{request_id}/execute", response_model=DeletionRequestOut)
def execute_deletion_request_endpoint(
    request_id: uuid.UUID,
    payload: DeletionRequestExecuteIn,
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_sensitive_roles(*_PRIVACY_ADMIN))],
    db: Annotated[Session, Depends(get_db)],
) -> DeletionRequestOut:
    """Execute deletion request and write append-only tombstone (blocked if legal hold)."""
    return execute_deletion_request(
        db,
        ctx=ctx,
        request_id=request_id,
        payload=payload,
        correlation_id=getattr(request.state, "trace_id", None),
    )


@router.post("/privacy/restore-reconcile", response_model=TombstoneReconcileOut)
def restore_reconcile_endpoint(
    request: Request,
    ctx: Annotated[TenantContext, Depends(require_sensitive_roles(*_PRIVACY_ADMIN))],
    db: Annotated[Session, Depends(get_db)],
) -> TombstoneReconcileOut:
    """Re-apply active deletion tombstones after database/object restoration (TC-20/30)."""
    return reapply_deletion_tombstones(
        db,
        ctx=ctx,
        correlation_id=getattr(request.state, "trace_id", None),
    )
