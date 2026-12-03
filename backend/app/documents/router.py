"""REST routes for quarantined document uploads and retrieval."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Header, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.auth.dependencies import TenantContext, get_db, get_settings_dep, require_roles
from app.core.config import Settings
from app.core.errors import AppProblemError
from app.documents.schemas import DocumentOut, DocumentRegisterIn, DocumentRegisterOut
from app.documents.service import (
    complete_quarantined_document,
    get_document_detail,
    register_quarantined_document,
)
from app.documents.storage import ObjectStoragePort

router = APIRouter(tags=["documents"])


def get_storage_dep(request: Request) -> ObjectStoragePort:
    return request.app.state.object_storage  # type: ignore[no-any-return]


@router.post(
    "/documents",
    response_model=DocumentRegisterOut,
    status_code=status.HTTP_201_CREATED,
)
def register_document(
    payload: DocumentRegisterIn,
    ctx: TenantContext = Depends(require_roles("coordinator")),
    settings: Settings = Depends(get_settings_dep),
    storage: ObjectStoragePort = Depends(get_storage_dep),
    db: Session = Depends(get_db),
) -> DocumentRegisterOut:
    """Register a quarantined document upload (coordinator, FR-05)."""
    out = register_quarantined_document(
        db,
        ctx=ctx,
        payload=payload,
        storage=storage,
        settings=settings,
    )
    db.commit()
    return out


@router.post(
    "/documents/{document_id}/complete",
    response_model=DocumentOut,
    status_code=status.HTTP_200_OK,
)
async def complete_document_upload(
    document_id: uuid.UUID,
    file: UploadFile = File(...),
    upload_token: str = Header(alias="X-Upload-Token"),
    ctx: TenantContext = Depends(require_roles("coordinator")),
    settings: Settings = Depends(get_settings_dep),
    storage: ObjectStoragePort = Depends(get_storage_dep),
    db: Session = Depends(get_db),
) -> DocumentOut:
    """Finalize upload, verify size/MIME/malware, and queue extraction if clean (FR-05)."""
    # Bounded read: read max_upload_bytes + 1 so oversized payloads fail fast without OOM.
    chunk = await file.read(settings.max_upload_bytes + 1)
    if len(chunk) > settings.max_upload_bytes:
        raise AppProblemError(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            code="PAYLOAD_TOO_LARGE",
            title="File size exceeds limit",
            detail="Uploaded file exceeds the P0 maximum byte limit.",
        )

    out = complete_quarantined_document(
        db,
        ctx=ctx,
        document_id=document_id,
        upload_token=upload_token,
        raw_bytes=chunk,
        storage=storage,
        settings=settings,
    )
    db.commit()
    return out


@router.get("/documents/{document_id}", response_model=DocumentOut)
def get_document(
    document_id: uuid.UUID,
    ctx: TenantContext = Depends(
        require_roles("coordinator", "pricing_officer", "reviewer", "manager")
    ),
    db: Session = Depends(get_db),
) -> DocumentOut:
    """Retrieve tenant-scoped document status and scan metadata."""
    return get_document_detail(db, ctx=ctx, document_id=document_id)
