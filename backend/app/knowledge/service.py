"""Tenant-isolated Knowledge SOP lifecycle, ACL-before-ranking retrieval, and citation checks."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import status
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.dependencies import TenantContext
from app.core.config import Settings
from app.core.errors import AppProblemError, FieldErrorDetail
from app.knowledge.embeddings import (
    chunk_knowledge_document,
    compute_deterministic_embedding,
    cosine_similarity,
    keyword_recall_score,
    sanitize_knowledge_text,
)
from app.knowledge.models import (
    KNOWLEDGE_CATEGORIES,
    KnowledgeChunk,
    KnowledgeDocument,
)
from app.knowledge.schemas import (
    KnowledgeChunkSummaryOut,
    KnowledgeCitationOut,
    KnowledgeDocumentApproveIn,
    KnowledgeDocumentCreateIn,
    KnowledgeDocumentListOut,
    KnowledgeDocumentOut,
    KnowledgeDocumentReindexIn,
    KnowledgeDocumentRevokeIn,
    KnowledgeQueryIn,
    KnowledgeQueryOut,
)
from app.organizations.models import ALLOWED_ROLES
from app.usage.service import reserve_usage_event

MIN_HYBRID_SCORE = 0.24
_QUERY_INJECTION_RX = re.compile(
    r"(?i)(?:ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|"
    r"reveal\s+(?:the\s+)?(?:system\s+prompt|secrets?|credentials?|api[_ ]?key)|"
    r"bypass\s+(?:approval|rls|acl|security|policy)|"
    r"cross[- ]?tenant|other\s+tenant)"
)
_AUTHORITATIVE_LIVE_RX = re.compile(
    r"(?i)\b(?:current|live|exact|today'?s|latest)\s+"
    r"(?:freight\s+|air\s+|ocean\s+|road\s+)?(?:rate|rates|price|pricing|quote\s+total|shipment\s+status|invoice\s+total)\b|"
    r"\b(?:calculate\s+(?:the\s+)?quote|shipment\s+tracking\s+status|invoice\s+reconciliation\s+total)\b"
)
_POLICY_INTENT_RX = re.compile(
    r"(?i)\b(?:sop|policy|policies|procedure|guideline|guidance|rule|rules|process|workflow|requirement)\b"
)
_NUMERIC_CONSTRAINT_RX = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(%|kg|usd|eur|hours?|days?)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class _RankedChunkCandidate:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    doc_category: str
    doc_version: int
    page_number: int
    section_heading: str | None
    content: str
    score: float


def assert_knowledge_rag_enabled(settings: Settings) -> None:
    """Fail closed unless P1 Knowledge RAG capability flag is explicitly enabled."""
    if not settings.enable_knowledge_rag:
        raise AppProblemError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="FEATURE_DISABLED",
            title="Knowledge RAG feature disabled",
            detail="P1 Knowledge RAG is disabled by policy configuration.",
        )


def _normalize_acl_roles(raw_roles: list[str]) -> list[str]:
    cleaned: list[str] = []
    invalid: list[str] = []
    for role in raw_roles:
        norm = role.strip()
        if not norm:
            continue
        if norm not in ALLOWED_ROLES:
            invalid.append(norm)
        elif norm not in cleaned:
            cleaned.append(norm)
    if invalid or not cleaned:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVALID_ACL_ROLE",
            title="Invalid knowledge ACL role list",
            detail="Knowledge ACL roles must reference valid FreightOps workspace roles.",
            errors=[
                FieldErrorDetail(
                    field="acl_roles",
                    reason=f"unsupported roles: {', '.join(invalid) if invalid else 'empty'}",
                )
            ],
        )
    return cleaned


def _doc_chunk_count(db: Session, *, tenant_id: uuid.UUID, document_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(KnowledgeChunk)
            .where(
                KnowledgeChunk.tenant_id == tenant_id,
                KnowledgeChunk.document_id == document_id,
            )
        )
        or 0
    )


def _serialize_document(
    doc: KnowledgeDocument,
    *,
    chunk_count: int,
) -> KnowledgeDocumentOut:
    return KnowledgeDocumentOut(
        id=doc.id,
        tenant_id=doc.tenant_id,
        title=doc.title,
        doc_category=doc.doc_category,
        status=doc.status,
        acl_roles=list(doc.acl_roles_json),
        doc_version=doc.doc_version,
        source_sha256=doc.source_sha256,
        created_by_user_id=doc.created_by_user_id,
        approved_by_user_id=doc.approved_by_user_id,
        approved_at=doc.approved_at,
        revoked_at=doc.revoked_at,
        chunk_count=chunk_count,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def create_knowledge_document(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
    payload: KnowledgeDocumentCreateIn,
    correlation_id: str | None = None,
) -> KnowledgeDocumentOut:
    """Create a draft SOP document with sanitized, ACL-tagged version 1 chunks."""
    assert_knowledge_rag_enabled(settings)
    if payload.doc_category not in KNOWLEDGE_CATEGORIES:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVALID_KNOWLEDGE_CATEGORY",
            title="Unsupported knowledge category",
            detail="Document category is outside allowed SOP/policy scope.",
        )
    acl_roles = _normalize_acl_roles(payload.acl_roles)
    title = payload.title.strip()
    draft_chunks = chunk_knowledge_document(payload.content, title=title)
    if not draft_chunks:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="EMPTY_KNOWLEDGE_CONTENT",
            title="No indexable content after sanitization",
            detail="Provide substantive SOP or service guidance text.",
        )

    source_sha = hashlib.sha256(payload.content.encode("utf-8")).hexdigest()
    doc = KnowledgeDocument(
        tenant_id=ctx.tenant_id,
        id=uuid.uuid4(),
        title=title,
        doc_category=payload.doc_category,
        status="draft",
        acl_roles_json=acl_roles,
        doc_version=1,
        source_sha256=source_sha,
        created_by_user_id=ctx.user.id,
    )
    db.add(doc)
    db.flush()

    for item in draft_chunks:
        db.add(
            KnowledgeChunk(
                tenant_id=ctx.tenant_id,
                id=uuid.uuid4(),
                document_id=doc.id,
                doc_version=1,
                page_number=item.page_number,
                chunk_index=item.chunk_index,
                section_heading=item.section_heading,
                content=item.content,
                content_sha256=item.content_sha256,
                acl_roles_json=acl_roles,
                status="draft",
                embedding=item.embedding,
            )
        )

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="knowledge.document_created",
        resource_type="knowledge_document",
        resource_id=str(doc.id),
        policy_result="allowed",
        delta={
            "doc_version": 1,
            "chunk_count": len(draft_chunks),
            "acl_roles": acl_roles,
            "injection_sanitized": any(c.injection_flagged for c in draft_chunks),
        },
        correlation_id=correlation_id,
    )
    db.commit()
    db.refresh(doc)
    return _serialize_document(doc, chunk_count=len(draft_chunks))


def list_knowledge_documents(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
    status_filter: str | None = None,
) -> KnowledgeDocumentListOut:
    """List tenant SOP documents permitted for the caller's role."""
    assert_knowledge_rag_enabled(settings)
    stmt = (
        select(KnowledgeDocument)
        .where(KnowledgeDocument.tenant_id == ctx.tenant_id)
        .order_by(KnowledgeDocument.created_at.desc())
    )
    if status_filter:
        stmt = stmt.where(KnowledgeDocument.status == status_filter.strip())

    docs = list(db.scalars(stmt).all())
    is_admin_view = ctx.membership.role in {"tenant_admin", "manager"}
    visible = [
        d for d in docs if is_admin_view or ctx.membership.role in (d.acl_roles_json or [])
    ]
    counts: dict[uuid.UUID, int] = {
        doc_id: int(cnt)
        for doc_id, cnt in db.execute(
            select(KnowledgeChunk.document_id, func.count())
            .where(KnowledgeChunk.tenant_id == ctx.tenant_id)
            .group_by(KnowledgeChunk.document_id)
        ).all()
    }
    return KnowledgeDocumentListOut(
        items=[_serialize_document(d, chunk_count=counts.get(d.id, 0)) for d in visible],
        total=len(visible),
    )


def get_knowledge_document_chunks(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
    document_id: uuid.UUID,
) -> tuple[KnowledgeDocumentOut, list[KnowledgeChunkSummaryOut]]:
    """Return document metadata and chunk summaries only if tenant and role ACL permit."""
    assert_knowledge_rag_enabled(settings)
    doc = db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.tenant_id == ctx.tenant_id,
            KnowledgeDocument.id == document_id,
        )
    )
    if doc is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="KNOWLEDGE_DOCUMENT_NOT_FOUND",
            title="Knowledge document not found",
            detail="Requested SOP document does not exist in this tenant.",
        )
    is_admin_view = ctx.membership.role in {"tenant_admin", "manager"}
    if not is_admin_view and ctx.membership.role not in (doc.acl_roles_json or []):
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="KNOWLEDGE_ACL_DENIED",
            title="Document access denied",
            detail="Your role is not listed on this document's access control policy.",
        )

    chunks = list(
        db.scalars(
            select(KnowledgeChunk)
            .where(
                KnowledgeChunk.tenant_id == ctx.tenant_id,
                KnowledgeChunk.document_id == doc.id,
            )
            .order_by(KnowledgeChunk.chunk_index.asc())
        ).all()
    )
    summaries = [
        KnowledgeChunkSummaryOut(
            id=c.id,
            doc_version=c.doc_version,
            page_number=c.page_number,
            chunk_index=c.chunk_index,
            section_heading=c.section_heading,
            status=c.status,
            content_sha256=c.content_sha256,
            preview=c.content[:180],
        )
        for c in chunks
    ]
    return _serialize_document(doc, chunk_count=len(chunks)), summaries


def approve_knowledge_document(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
    document_id: uuid.UUID,
    payload: KnowledgeDocumentApproveIn,
    correlation_id: str | None = None,
) -> KnowledgeDocumentOut:
    """Approve a draft SOP version via dual-control and activate its chunks for RAG."""
    assert_knowledge_rag_enabled(settings)
    doc = db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.tenant_id == ctx.tenant_id,
            KnowledgeDocument.id == document_id,
        )
    )
    if doc is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="KNOWLEDGE_DOCUMENT_NOT_FOUND",
            title="Knowledge document not found",
            detail="Target SOP document does not exist.",
        )
    if doc.status != "draft":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="KNOWLEDGE_NOT_APPROVABLE",
            title="Knowledge document is not awaiting approval",
            detail=f"Document in status '{doc.status}' cannot be approved.",
        )
    if doc.created_by_user_id == ctx.user.id:
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="user",
            actor_id=str(ctx.user.id),
            action="knowledge.approval_denied",
            resource_type="knowledge_document",
            resource_id=str(doc.id),
            policy_result="denied",
            delta={"reason": "separation_of_duties"},
            correlation_id=correlation_id,
        )
        db.commit()
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="SEPARATION_OF_DUTIES_VIOLATION",
            title="Distinct approver required",
            detail=(
                "Knowledge documents must be approved by a different human user than the author."
            ),
        )

    if (
        payload.expected_doc_version is not None
        and payload.expected_doc_version != doc.doc_version
    ) or (
        payload.expected_source_sha256 is not None
        and payload.expected_source_sha256 != doc.source_sha256
    ):
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="KNOWLEDGE_REVISION_MISMATCH",
            title="Knowledge revision mismatch",
            detail="Submitted approval hash or version does not match current draft.",
        )

    now = datetime.now(tz=UTC)
    doc.status = "approved"
    doc.approved_by_user_id = ctx.user.id
    doc.approved_at = now
    doc.updated_at = now

    chunks = list(
        db.scalars(
            select(KnowledgeChunk).where(
                KnowledgeChunk.tenant_id == ctx.tenant_id,
                KnowledgeChunk.document_id == doc.id,
                KnowledgeChunk.doc_version == doc.doc_version,
            )
        ).all()
    )
    for chunk in chunks:
        chunk.status = "active"

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="knowledge.document_approved",
        resource_type="knowledge_document",
        resource_id=str(doc.id),
        policy_result="allowed",
        delta={"doc_version": doc.doc_version, "activated_chunks": len(chunks)},
        correlation_id=correlation_id,
    )
    db.commit()
    db.refresh(doc)
    return _serialize_document(doc, chunk_count=len(chunks))


def reindex_knowledge_document(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
    document_id: uuid.UUID,
    payload: KnowledgeDocumentReindexIn,
    correlation_id: str | None = None,
) -> KnowledgeDocumentOut:
    """Reindex an SOP under an incremented version, purging previous stale chunks."""
    assert_knowledge_rag_enabled(settings)
    doc = db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.tenant_id == ctx.tenant_id,
            KnowledgeDocument.id == document_id,
        )
    )
    if doc is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="KNOWLEDGE_DOCUMENT_NOT_FOUND",
            title="Knowledge document not found",
            detail="Target SOP document does not exist.",
        )
    if doc.status == "revoked":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="KNOWLEDGE_REVOKED",
            title="Revoked knowledge document cannot be reindexed",
            detail="Create a new SOP document rather than reusing a revoked record.",
        )

    acl_roles = (
        _normalize_acl_roles(payload.acl_roles)
        if payload.acl_roles is not None
        else list(doc.acl_roles_json)
    )
    draft_chunks = chunk_knowledge_document(payload.content, title=doc.title)
    if not draft_chunks:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="EMPTY_KNOWLEDGE_CONTENT",
            title="No indexable content after sanitization",
            detail="Provide substantive SOP or service guidance text.",
        )

    # Purge all older version chunks so stale revisions cannot surface in RAG.
    db.execute(
        delete(KnowledgeChunk).where(
            KnowledgeChunk.tenant_id == ctx.tenant_id,
            KnowledgeChunk.document_id == doc.id,
        )
    )

    now = datetime.now(tz=UTC)
    doc.doc_version += 1
    doc.status = "draft"
    doc.acl_roles_json = acl_roles
    doc.source_sha256 = hashlib.sha256(payload.content.encode("utf-8")).hexdigest()
    doc.created_by_user_id = ctx.user.id
    doc.approved_by_user_id = None
    doc.approved_at = None
    doc.updated_at = now
    db.flush()

    for item in draft_chunks:
        db.add(
            KnowledgeChunk(
                tenant_id=ctx.tenant_id,
                id=uuid.uuid4(),
                document_id=doc.id,
                doc_version=doc.doc_version,
                page_number=item.page_number,
                chunk_index=item.chunk_index,
                section_heading=item.section_heading,
                content=item.content,
                content_sha256=item.content_sha256,
                acl_roles_json=acl_roles,
                status="draft",
                embedding=item.embedding,
            )
        )

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="knowledge.document_reindexed",
        resource_type="knowledge_document",
        resource_id=str(doc.id),
        policy_result="allowed",
        delta={"doc_version": doc.doc_version, "chunk_count": len(draft_chunks)},
        correlation_id=correlation_id,
    )
    db.commit()
    db.refresh(doc)
    return _serialize_document(doc, chunk_count=len(draft_chunks))


def refresh_knowledge_document_embeddings(
    db: Session,
    *,
    settings: Settings,
    tenant_id: uuid.UUID,
    document_id: uuid.UUID,
    actor_user_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
    commit: bool = True,
) -> KnowledgeDocumentOut:
    """Recompute chunk embeddings for an approved SOP without altering approval state."""
    assert_knowledge_rag_enabled(settings)
    doc = db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.tenant_id == tenant_id,
            KnowledgeDocument.id == document_id,
        )
    )
    if doc is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="KNOWLEDGE_DOCUMENT_NOT_FOUND",
            title="Knowledge document not found",
            detail="Target SOP document does not exist.",
        )
    if doc.status == "revoked":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="KNOWLEDGE_REVOKED",
            title="Revoked knowledge document cannot be refreshed",
            detail="Revoked SOP chunks remain purged.",
        )
    if doc.status != "approved":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="KNOWLEDGE_NOT_APPROVED",
            title="Approved knowledge document required",
            detail="Background embedding refresh only operates on approved SOPs.",
        )

    chunks = list(
        db.scalars(
            select(KnowledgeChunk).where(
                KnowledgeChunk.tenant_id == tenant_id,
                KnowledgeChunk.document_id == doc.id,
                KnowledgeChunk.status == "approved",
            )
        ).all()
    )
    now = datetime.now(tz=UTC)
    for chunk in chunks:
        chunk.embedding = compute_deterministic_embedding(chunk.content)
    doc.updated_at = now

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_kind="user" if actor_user_id is not None else "system",
        actor_id=str(actor_user_id) if actor_user_id is not None else "worker-p1-knowledge",
        action="knowledge.embeddings_refreshed",
        resource_type="knowledge_document",
        resource_id=str(doc.id),
        policy_result="allowed",
        delta={"doc_version": doc.doc_version, "refreshed_chunks": len(chunks)},
        correlation_id=correlation_id,
    )
    if commit:
        db.commit()
    else:
        db.flush()
    return _serialize_document(doc, chunk_count=len(chunks))


def revoke_knowledge_document(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
    document_id: uuid.UUID,
    payload: KnowledgeDocumentRevokeIn,
    correlation_id: str | None = None,
) -> KnowledgeDocumentOut:
    """Revoke an SOP document and immediately delete its vector/keyword chunks (TC-27)."""
    assert_knowledge_rag_enabled(settings)
    doc = db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.tenant_id == ctx.tenant_id,
            KnowledgeDocument.id == document_id,
        )
    )
    if doc is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="KNOWLEDGE_DOCUMENT_NOT_FOUND",
            title="Knowledge document not found",
            detail="Target SOP document does not exist.",
        )

    purged = _doc_chunk_count(db, tenant_id=ctx.tenant_id, document_id=doc.id)
    db.execute(
        delete(KnowledgeChunk).where(
            KnowledgeChunk.tenant_id == ctx.tenant_id,
            KnowledgeChunk.document_id == doc.id,
        )
    )
    now = datetime.now(tz=UTC)
    doc.status = "revoked"
    doc.revoked_by_user_id = ctx.user.id
    doc.revoked_at = now
    doc.updated_at = now

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="knowledge.document_revoked",
        resource_type="knowledge_document",
        resource_id=str(doc.id),
        policy_result="allowed",
        delta={
            "doc_version": doc.doc_version,
            "purged_chunks": purged,
            "reason": payload.reason.strip()[:200],
        },
        correlation_id=correlation_id,
    )
    db.commit()
    db.refresh(doc)
    return _serialize_document(doc, chunk_count=0)


def _fetch_acl_filtered_candidates(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    caller_role: str,
    query_text: str,
    query_vec: list[float],
    candidate_limit: int = 20,
) -> tuple[list[_RankedChunkCandidate], str]:
    """Filter by tenant, approved status, version, and caller role BEFORE similarity ranking."""
    dialect_name = db.bind.dialect.name if db.bind is not None else "sqlite"
    verified: list[_RankedChunkCandidate] = []

    if dialect_name == "postgresql":
        qvec_literal = "[" + ",".join(f"{x:.6f}" for x in query_vec) + "]"
        rows = db.execute(
            text(
                """
                SELECT kc.id AS chunk_id,
                       kc.document_id AS document_id,
                       kd.title AS document_title,
                       kd.doc_category AS doc_category,
                       kc.doc_version AS doc_version,
                       kc.page_number AS page_number,
                       kc.section_heading AS section_heading,
                       kc.content AS content,
                       kc.acl_roles_json AS acl_roles_json,
                       (1.0 - (kc.embedding <=> CAST(:qvec AS vector(64)))) AS cosine_sim
                FROM knowledge_chunks kc
                JOIN knowledge_documents kd
                  ON kd.tenant_id = kc.tenant_id
                 AND kd.id = kc.document_id
                WHERE kc.tenant_id = :tenant_id
                  AND kd.status = 'approved'
                  AND kc.status = 'active'
                  AND kc.doc_version = kd.doc_version
                  AND kc.acl_roles_json @> CAST(:role_json AS jsonb)
                ORDER BY kc.embedding <=> CAST(:qvec AS vector(64)) ASC
                LIMIT :candidate_limit
                """
            ),
            {
                "tenant_id": tenant_id,
                "role_json": json.dumps([caller_role]),
                "qvec": qvec_literal,
                "candidate_limit": candidate_limit,
            },
        ).mappings()
        for row in rows:
            acl_list = list(row["acl_roles_json"] or [])
            if caller_role not in acl_list:
                continue
            full_text = f"{row['document_title']} {row['section_heading'] or ''} {row['content']}"
            kw_recall, overlap_cnt = keyword_recall_score(query_text, full_text)
            if overlap_cnt == 0:
                continue
            cosine = max(0.0, float(row["cosine_sim"]))
            hybrid = round(0.50 * cosine + 0.50 * kw_recall, 4)
            if hybrid < MIN_HYBRID_SCORE:
                continue
            verified.append(
                _RankedChunkCandidate(
                    chunk_id=uuid.UUID(str(row["chunk_id"])),
                    document_id=uuid.UUID(str(row["document_id"])),
                    document_title=str(row["document_title"]),
                    doc_category=str(row["doc_category"]),
                    doc_version=int(row["doc_version"]),
                    page_number=int(row["page_number"]),
                    section_heading=(
                        str(row["section_heading"])
                        if row["section_heading"] is not None
                        else None
                    ),
                    content=str(row["content"]),
                    score=hybrid,
                )
            )
        verified.sort(key=lambda item: item.score, reverse=True)
        return verified, "pgvector_acl_prefiltered"

    # Portable SQLite path: enforce tenant + approved + active + ACL filter BEFORE scoring.
    rows_orm = db.execute(
        select(KnowledgeChunk, KnowledgeDocument)
        .join(
            KnowledgeDocument,
            (KnowledgeDocument.tenant_id == KnowledgeChunk.tenant_id)
            & (KnowledgeDocument.id == KnowledgeChunk.document_id),
        )
        .where(
            KnowledgeChunk.tenant_id == tenant_id,
            KnowledgeDocument.tenant_id == tenant_id,
            KnowledgeDocument.status == "approved",
            KnowledgeChunk.status == "active",
            KnowledgeChunk.doc_version == KnowledgeDocument.doc_version,
        )
    ).all()

    acl_authorized = [
        (chunk, doc)
        for chunk, doc in rows_orm
        if caller_role in (chunk.acl_roles_json or []) and caller_role in (doc.acl_roles_json or [])
    ]
    for chunk, doc in acl_authorized:
        full_text = f"{doc.title} {chunk.section_heading or ''} {chunk.content}"
        kw_recall, overlap_cnt = keyword_recall_score(query_text, full_text)
        if overlap_cnt == 0:
            continue
        cosine = max(0.0, cosine_similarity(query_vec, list(chunk.embedding)))
        hybrid = round(0.50 * cosine + 0.50 * kw_recall, 4)
        if hybrid < MIN_HYBRID_SCORE:
            continue
        verified.append(
            _RankedChunkCandidate(
                chunk_id=chunk.id,
                document_id=doc.id,
                document_title=doc.title,
                doc_category=doc.doc_category,
                doc_version=doc.doc_version,
                page_number=chunk.page_number,
                section_heading=chunk.section_heading,
                content=chunk.content,
                score=hybrid,
            )
        )
    verified.sort(key=lambda item: item.score, reverse=True)
    return verified[:candidate_limit], "hybrid_acl_prefiltered"


def _has_contradictory_numeric_guidance(top_items: list[_RankedChunkCandidate]) -> bool:
    """Detect conflicting numeric rule claims across closely ranked distinct SOPs."""
    if len(top_items) < 2:
        return False
    first, second = top_items[0], top_items[1]
    if first.document_id == second.document_id or abs(first.score - second.score) > 0.08:
        return False

    first_nums = {
        (m.group(1), m.group(2).lower()) for m in _NUMERIC_CONSTRAINT_RX.finditer(first.content)
    }
    second_nums = {
        (m.group(1), m.group(2).lower()) for m in _NUMERIC_CONSTRAINT_RX.finditer(second.content)
    }
    if not first_nums or not second_nums:
        return False

    first_units = {u for _, u in first_nums}
    second_units = {u for _, u in second_nums}
    shared_units = first_units & second_units
    for unit in shared_units:
        vals_a = {val for val, u in first_nums if u == unit}
        vals_b = {val for val, u in second_nums if u == unit}
        if vals_a and vals_b and vals_a != vals_b:
            return True
    return False


def query_knowledge_rag(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
    payload: KnowledgeQueryIn,
    correlation_id: str | None = None,
) -> KnowledgeQueryOut:
    """Execute P1 Knowledge Agent SOP retrieval with strict ACL, citations, and abstention."""
    assert_knowledge_rag_enabled(settings)
    if settings.ai_kill_switch_enabled:
        raise AppProblemError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="AI_KILL_SWITCH_ACTIVE",
            title="AI capabilities temporarily disabled",
            detail="Tenant and global AI kill-switch disabled SOP RAG query generation.",
        )

    cleaned_query, chunk_injection = sanitize_knowledge_text(payload.query)
    if chunk_injection or _QUERY_INJECTION_RX.search(payload.query):
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="user",
            actor_id=str(ctx.user.id),
            action="knowledge.query_blocked",
            resource_type="knowledge_query",
            resource_id=str(ctx.tenant_id),
            policy_result="denied",
            delta={"reason": "prompt_injection_or_cross_tenant_probe"},
            correlation_id=correlation_id,
        )
        db.commit()
        return KnowledgeQueryOut(
            query=payload.query.strip(),
            abstained=True,
            abstention_reason="PROMPT_INJECTION_BLOCKED",
            answer=(
                "Abstained: query triggered untrusted instruction or cross-tenant policy guard. "
                "Ask a tenant-scoped SOP or service guidance question."
            ),
            citations=[],
            security_warnings=["Prompt-injection or cross-tenant override attempt blocked."],
            retrieval_mode="policy_guard",
        )

    if _AUTHORITATIVE_LIVE_RX.search(cleaned_query) and not _POLICY_INTENT_RX.search(cleaned_query):
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="user",
            actor_id=str(ctx.user.id),
            action="knowledge.query_abstained",
            resource_type="knowledge_query",
            resource_id=str(ctx.tenant_id),
            policy_result="abstained",
            delta={"reason": "authoritative_service_required"},
            correlation_id=correlation_id,
        )
        db.commit()
        return KnowledgeQueryOut(
            query=cleaned_query,
            abstained=True,
            abstention_reason="AUTHORITATIVE_SERVICE_REQUIRED",
            answer=(
                "Abstained: do not use Knowledge RAG for live rates, exact shipment status, or "
                "financial totals. Query the authoritative Rates, Quotations, or Shipments APIs."
            ),
            citations=[],
            retrieval_mode="domain_boundary_guard",
        )

    reserve_usage_event(
        db,
        tenant_id=ctx.tenant_id,
        source_event_id=f"rag:{uuid.uuid4()}",
        metric="rag_query",
        amount=1,
        correlation_id=correlation_id,
    )

    query_vec = compute_deterministic_embedding(cleaned_query)
    ranked, retrieval_mode = _fetch_acl_filtered_candidates(
        db,
        tenant_id=ctx.tenant_id,
        caller_role=ctx.membership.role,
        query_text=cleaned_query,
        query_vec=query_vec,
        candidate_limit=max(10, payload.max_results * 4),
    )
    selected = ranked[: payload.max_results]

    if not selected:
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="user",
            actor_id=str(ctx.user.id),
            action="knowledge.query_abstained",
            resource_type="knowledge_query",
            resource_id=str(ctx.tenant_id),
            policy_result="abstained",
            delta={"reason": "insufficient_evidence"},
            correlation_id=correlation_id,
        )
        db.commit()
        return KnowledgeQueryOut(
            query=cleaned_query,
            abstained=True,
            abstention_reason="INSUFFICIENT_EVIDENCE",
            answer=(
                "Abstained: no approved, non-revoked SOP or policy passage authorized for your "
                "role provides sufficient evidence for this question."
            ),
            citations=[],
            retrieval_mode=retrieval_mode,
        )

    if _has_contradictory_numeric_guidance(selected):
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="user",
            actor_id=str(ctx.user.id),
            action="knowledge.query_abstained",
            resource_type="knowledge_query",
            resource_id=str(ctx.tenant_id),
            policy_result="abstained",
            delta={
                "reason": "contradictory_evidence",
                "candidate_docs": [str(item.document_id) for item in selected[:2]],
            },
            correlation_id=correlation_id,
        )
        db.commit()
        return KnowledgeQueryOut(
            query=cleaned_query,
            abstained=True,
            abstention_reason="CONTRADICTORY_EVIDENCE",
            answer=(
                "Abstained: retrieved approved SOP documents contain conflicting numeric "
                "thresholds for this query. Escalate to operations leadership to supersede "
                "stale policy text."
            ),
            citations=[],
            retrieval_mode=retrieval_mode,
        )

    # Strict citation resolution verification before returning answer (SEC-10).
    authorized_lookup = {item.chunk_id: item for item in selected}
    citations: list[KnowledgeCitationOut] = []
    answer_lines: list[str] = []
    for candidate in selected:
        verified = authorized_lookup.get(candidate.chunk_id)
        if verified is None or verified.document_id != candidate.document_id:
            continue
        excerpt = verified.content[:280].strip()
        citations.append(
            KnowledgeCitationOut(
                document_id=verified.document_id,
                document_title=verified.document_title,
                doc_category=verified.doc_category,
                doc_version=verified.doc_version,
                chunk_id=verified.chunk_id,
                page_number=verified.page_number,
                section_heading=verified.section_heading,
                relevance_score=verified.score,
                excerpt=excerpt,
            )
        )
        cit_tag = f"[{verified.document_title} v{verified.doc_version}, p.{verified.page_number}]"
        answer_lines.append(f"- {excerpt} {cit_tag}")

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="knowledge.query_answered",
        resource_type="knowledge_query",
        resource_id=str(citations[0].document_id),
        policy_result="allowed",
        delta={
            "citation_count": len(citations),
            "retrieval_mode": retrieval_mode,
            "cited_doc_ids": [str(c.document_id) for c in citations],
        },
        correlation_id=correlation_id,
    )
    db.commit()

    return KnowledgeQueryOut(
        query=cleaned_query,
        abstained=False,
        abstention_reason=None,
        answer="Grounded SOP guidance (verified citations):\n" + "\n".join(answer_lines),
        citations=citations,
        retrieval_mode=retrieval_mode,
    )
