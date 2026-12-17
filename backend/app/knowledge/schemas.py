"""Pydantic schemas for P1 tenant-isolated Knowledge SOP RAG (FR-28, TC-27)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

KnowledgeCategory = Literal["sop", "policy", "service_guidance", "quote_precedent"]


class KnowledgeDocumentCreateIn(BaseModel):
    """Create a draft SOP, policy, or service guidance document for chunking & approval."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=3, max_length=200)
    doc_category: KnowledgeCategory = "sop"
    acl_roles: list[str] = Field(
        default_factory=lambda: [
            "coordinator",
            "pricing_officer",
            "reviewer",
            "manager",
            "tenant_admin",
        ],
        min_length=1,
    )
    content: str = Field(min_length=10, max_length=100_000)


class KnowledgeDocumentApproveIn(BaseModel):
    """Explicit dual-control approval bound to exact document version and SHA-256."""

    model_config = ConfigDict(extra="forbid")

    expected_doc_version: int = Field(ge=1)
    expected_source_sha256: str = Field(min_length=64, max_length=64)


class KnowledgeDocumentReindexIn(BaseModel):
    """Reindex document content/ACL under a new explicit draft version."""

    model_config = ConfigDict(extra="forbid")

    acl_roles: list[str] | None = Field(default=None, min_length=1)
    content: str = Field(min_length=10, max_length=100_000)


class KnowledgeDocumentRevokeIn(BaseModel):
    """Revoke an SOP document and immediately purge all indexed vector chunks."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=300)


class KnowledgeChunkSummaryOut(BaseModel):
    """Sanitized summary metadata for an indexed chunk."""

    id: uuid.UUID
    doc_version: int
    page_number: int
    chunk_index: int
    section_heading: str | None
    status: str
    content_sha256: str
    preview: str


class KnowledgeDocumentOut(BaseModel):
    """Knowledge document record with governance and chunk metadata."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    title: str
    doc_category: str
    status: str
    acl_roles: list[str]
    doc_version: int
    source_sha256: str
    created_by_user_id: uuid.UUID
    approved_by_user_id: uuid.UUID | None
    approved_at: datetime | None
    revoked_at: datetime | None
    chunk_count: int
    created_at: datetime
    updated_at: datetime


class KnowledgeDocumentListOut(BaseModel):
    """List response for tenant knowledge documents visible to the caller's role."""

    items: list[KnowledgeDocumentOut]
    total: int


class KnowledgeQueryIn(BaseModel):
    """Scoped SOP / guidance RAG query."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=3, max_length=1000)
    max_results: int = Field(default=3, ge=1, le=5)


class KnowledgeCitationOut(BaseModel):
    """Verified citation bound to an accessible approved SOP chunk."""

    document_id: uuid.UUID
    document_title: str
    doc_category: str
    doc_version: int
    chunk_id: uuid.UUID
    page_number: int
    section_heading: str | None
    relevance_score: float
    excerpt: str


class KnowledgeQueryOut(BaseModel):
    """Grounded SOP answer or strict abstention with verified citations."""

    query: str
    abstained: bool
    abstention_reason: str | None
    answer: str
    citations: list[KnowledgeCitationOut]
    security_warnings: list[str] = Field(default_factory=list)
    retrieval_mode: str
