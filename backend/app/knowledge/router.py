"""FastAPI endpoints for P1 tenant-isolated Knowledge SOP RAG (FR-28, TC-27)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    TenantContext,
    get_db,
    get_settings_dep,
    get_tenant_context,
    require_roles,
)
from app.core.config import Settings
from app.core.idempotency import IdempotencyKey, run_idempotent_create
from app.knowledge.schemas import (
    KnowledgeChunkSummaryOut,
    KnowledgeDocumentApproveIn,
    KnowledgeDocumentCreateIn,
    KnowledgeDocumentListOut,
    KnowledgeDocumentOut,
    KnowledgeDocumentReindexIn,
    KnowledgeDocumentRevokeIn,
    KnowledgeQueryIn,
    KnowledgeQueryOut,
)
from app.knowledge.service import (
    approve_knowledge_document,
    create_knowledge_document,
    get_knowledge_document_chunks,
    list_knowledge_documents,
    query_knowledge_rag,
    reindex_knowledge_document,
    revoke_knowledge_document,
)

router = APIRouter(prefix="/knowledge", tags=["knowledge-rag"])


@router.post(
    "/documents",
    response_model=KnowledgeDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
def create_sop_document_endpoint(
    payload: KnowledgeDocumentCreateIn,
    request: Request,
    ctx: TenantContext = Depends(
        require_roles("tenant_admin", "manager", "pricing_officer", "coordinator")
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
    idempotency_key: IdempotencyKey = None,
) -> KnowledgeDocumentOut:
    """Create a tenant-scoped draft SOP/policy document for dual-control approval."""
    return run_idempotent_create(
        db,
        tenant_id=ctx.tenant_id,
        actor_id=ctx.user.id,
        route="POST:/api/v1/knowledge/documents",
        idempotency_key=idempotency_key,
        payload=payload,
        response_status=status.HTTP_201_CREATED,
        create=lambda: create_knowledge_document(
            db,
            settings=settings,
            ctx=ctx,
            payload=payload,
            correlation_id=getattr(request.state, "trace_id", None),
        ),
        load=lambda document_id: get_knowledge_document_chunks(
            db, settings=settings, ctx=ctx, document_id=document_id
        )[0],
    )


@router.get("/documents", response_model=KnowledgeDocumentListOut)
def list_sop_documents_endpoint(
    status_filter: str | None = Query(default=None, alias="status"),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> KnowledgeDocumentListOut:
    """List tenant SOP documents visible to the caller's role."""
    return list_knowledge_documents(
        db,
        settings=settings,
        ctx=ctx,
        status_filter=status_filter,
    )


@router.get("/documents/{document_id}/chunks", response_model=list[KnowledgeChunkSummaryOut])
def list_sop_document_chunks_endpoint(
    document_id: uuid.UUID,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> list[KnowledgeChunkSummaryOut]:
    """List versioned chunks for an authorized tenant SOP document."""
    _, chunks = get_knowledge_document_chunks(
        db,
        settings=settings,
        ctx=ctx,
        document_id=document_id,
    )
    return chunks


@router.post("/documents/{document_id}/approve", response_model=KnowledgeDocumentOut)
def approve_sop_document_endpoint(
    document_id: uuid.UUID,
    payload: KnowledgeDocumentApproveIn,
    request: Request,
    ctx: TenantContext = Depends(
        require_roles("tenant_admin", "manager", "reviewer", require_mfa=True)
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> KnowledgeDocumentOut:
    """Approve a draft SOP version with MFA dual-control and activate chunks."""
    return approve_knowledge_document(
        db,
        settings=settings,
        ctx=ctx,
        document_id=document_id,
        payload=payload,
        correlation_id=getattr(request.state, "trace_id", None),
    )


@router.post("/documents/{document_id}/reindex", response_model=KnowledgeDocumentOut)
def reindex_sop_document_endpoint(
    document_id: uuid.UUID,
    payload: KnowledgeDocumentReindexIn,
    request: Request,
    ctx: TenantContext = Depends(require_roles("tenant_admin", "manager", "pricing_officer")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> KnowledgeDocumentOut:
    """Reindex an SOP under an incremented version, purging stale chunks."""
    return reindex_knowledge_document(
        db,
        settings=settings,
        ctx=ctx,
        document_id=document_id,
        payload=payload,
        correlation_id=getattr(request.state, "trace_id", None),
    )


@router.post("/documents/{document_id}/revoke", response_model=KnowledgeDocumentOut)
def revoke_sop_document_endpoint(
    document_id: uuid.UUID,
    payload: KnowledgeDocumentRevokeIn,
    request: Request,
    ctx: TenantContext = Depends(require_roles("tenant_admin", "manager", require_mfa=True)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> KnowledgeDocumentOut:
    """Revoke an SOP document and immediately purge all vector/keyword chunks."""
    return revoke_knowledge_document(
        db,
        settings=settings,
        ctx=ctx,
        document_id=document_id,
        payload=payload,
        correlation_id=getattr(request.state, "trace_id", None),
    )


@router.post("/query", response_model=KnowledgeQueryOut)
def query_sop_knowledge_endpoint(
    payload: KnowledgeQueryIn,
    request: Request,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> KnowledgeQueryOut:
    """Query tenant-isolated approved SOP knowledge with grounded citations or abstention."""
    return query_knowledge_rag(
        db,
        settings=settings,
        ctx=ctx,
        payload=payload,
        correlation_id=getattr(request.state, "trace_id", None),
    )
