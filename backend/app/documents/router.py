"""REST routes for quarantined document uploads and retrieval."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Header, Query, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.auth.dependencies import TenantContext, get_db, get_settings_dep, require_roles
from app.core.config import Settings
from app.core.errors import AppProblemError
from app.core.pagination import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT, CursorPage
from app.documents.extraction import (
    DocumentCompareIn,
    DocumentCompareOut,
    DocumentExtractIn,
    DocumentExtractionOut,
    DocumentLinkShipmentIn,
    compare_extracted_documents,
    extract_and_match_document,
    link_document_to_shipment,
)
from app.documents.schemas import (
    DocumentOut,
    DocumentRegisterIn,
    DocumentRegisterOut,
    DocumentScanStateFilter,
)
from app.documents.service import (
    complete_quarantined_document,
    get_document_detail,
    list_documents,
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

    def complete_and_commit() -> DocumentOut:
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

    # In a worker thread: storage, scanning and waiting for a copy must not stop other requests.
    return await run_in_threadpool(complete_and_commit)


@router.get("/documents", response_model=CursorPage[DocumentOut])
def list_documents_endpoint(
    cursor: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    scan_state: DocumentScanStateFilter | None = Query(default=None),
    ctx: TenantContext = Depends(
        require_roles("coordinator", "pricing_officer", "reviewer", "manager")
    ),
    settings: Settings = Depends(get_settings_dep),
    db: Session = Depends(get_db),
) -> CursorPage[DocumentOut]:
    """List tenant document status and scan metadata, newest first (never file content)."""
    return list_documents(
        db,
        ctx=ctx,
        settings=settings,
        scan_state=scan_state,
        cursor=cursor,
        limit=limit,
    )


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


@router.post("/documents/{document_id}/extract", response_model=DocumentExtractionOut)
def extract_document_endpoint(
    document_id: uuid.UUID,
    payload: DocumentExtractIn,
    request: Request,
    ctx: TenantContext = Depends(require_roles("coordinator", "reviewer", "manager")),
    db: Session = Depends(get_db),
) -> DocumentExtractionOut:
    """Extract clean document fields and run deterministic shipment matching (TC-09)."""
    return extract_and_match_document(
        db,
        ctx=ctx,
        document_id=document_id,
        payload=payload,
        correlation_id=getattr(request.state, "trace_id", None),
    )


@router.post("/documents/{document_id}/link-shipment", response_model=DocumentExtractionOut)
def link_document_shipment_endpoint(
    document_id: uuid.UUID,
    payload: DocumentLinkShipmentIn,
    request: Request,
    ctx: TenantContext = Depends(require_roles("coordinator", "reviewer", "manager")),
    db: Session = Depends(get_db),
) -> DocumentExtractionOut:
    """Manually confirm linkage between a tenant document and shipment."""
    return link_document_to_shipment(
        db,
        ctx=ctx,
        document_id=document_id,
        shipment_id=payload.shipment_id,
        correlation_id=getattr(request.state, "trace_id", None),
    )


@router.post("/documents/compare", response_model=DocumentCompareOut)
def compare_documents_endpoint(
    payload: DocumentCompareIn,
    request: Request,
    ctx: TenantContext = Depends(require_roles("coordinator", "reviewer", "manager")),
    db: Session = Depends(get_db),
) -> DocumentCompareOut:
    """Compare semantically matching fields across tenant documents and flag mismatches."""
    return compare_extracted_documents(
        db,
        ctx=ctx,
        payload=payload,
        correlation_id=getattr(request.state, "trace_id", None),
    )
