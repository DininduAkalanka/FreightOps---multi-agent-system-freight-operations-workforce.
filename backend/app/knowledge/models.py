"""SQLAlchemy models for tenant-isolated SOP documents and pgvector-backed chunks (FR-28)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    PrimaryKeyConstraint,
    String,
    Text,
    Uuid,
    cast,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.elements import BindParameter, ColumnElement
from sqlalchemy.types import TypeDecorator, TypeEngine, UserDefinedType

from app.core.database import Base

EMBEDDING_DIMENSIONS = 64

KNOWLEDGE_CATEGORIES: frozenset[str] = frozenset(
    {"sop", "policy", "service_guidance", "quote_precedent"}
)
KNOWLEDGE_STATUSES: frozenset[str] = frozenset({"draft", "approved", "revoked", "deleted"})


class PGVectorColumn(UserDefinedType[list[float]]):
    """PostgreSQL pgvector column type without requiring an external driver wheel."""

    cache_ok = True

    def __init__(self, dimensions: int = EMBEDDING_DIMENSIONS) -> None:
        self.dimensions = dimensions

    def get_col_spec(self, **_kw: Any) -> str:
        return f"vector({self.dimensions})"

    def bind_expression(
        self, bindvalue: BindParameter[list[float]]
    ) -> ColumnElement[list[float]] | None:
        return cast(bindvalue, self)


class EmbeddingVectorType(TypeDecorator[list[float]]):
    """Stores embeddings as pgvector vector(N) on PostgreSQL and JSON array on SQLite."""

    impl = JSON
    cache_ok = True

    def __init__(self, dimensions: int = EMBEDDING_DIMENSIONS) -> None:
        super().__init__()
        self.dimensions = dimensions

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(PGVectorColumn(self.dimensions))
        return dialect.type_descriptor(JSON())

    def process_bind_param(self, value: list[float] | None, dialect: Dialect) -> Any:
        if value is None:
            return None
        normalized = [round(float(x), 6) for x in value]
        if dialect.name == "postgresql":
            return "[" + ",".join(f"{x:.6f}" for x in normalized) + "]"
        return normalized

    def process_result_value(self, value: Any, _dialect: Dialect) -> list[float] | None:
        if value is None:
            return None
        if isinstance(value, str):
            trimmed = value.strip().strip("[]")
            if not trimmed:
                return []
            return [float(part.strip()) for part in trimmed.split(",") if part.strip()]
        return [float(x) for x in value]


class KnowledgeDocument(Base):
    """Tenant-scoped approved SOP / policy / guidance document metadata."""

    __tablename__ = "knowledge_documents"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), default=uuid.uuid4, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    doc_category: Mapped[str] = mapped_column(String(32), nullable=False, default="sop")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    acl_roles_json: Mapped[list[str]] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=False,
        default=lambda: ["coordinator", "pricing_officer", "reviewer", "manager", "tenant_admin"],
    )
    doc_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(tz=UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        onupdate=lambda: datetime.now(tz=UTC),
        nullable=False,
    )

    __table_args__ = (
        PrimaryKeyConstraint("tenant_id", "id", name="pk_knowledge_documents"),
    )


class KnowledgeChunk(Base):
    """Chunked, ACL-tagged, version-bound SOP segment with pgvector embedding."""

    __tablename__ = "knowledge_chunks"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), default=uuid.uuid4, nullable=False)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    doc_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    section_heading: Mapped[str | None] = mapped_column(String(200), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    acl_roles_json: Mapped[list[str]] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=False,
        default=list,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    embedding: Mapped[list[float]] = mapped_column(
        EmbeddingVectorType(EMBEDDING_DIMENSIONS),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(tz=UTC), nullable=False
    )

    __table_args__ = (
        PrimaryKeyConstraint("tenant_id", "id", name="pk_knowledge_chunks"),
        ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["knowledge_documents.tenant_id", "knowledge_documents.id"],
            name="fk_knowledge_chunks_document",
            ondelete="CASCADE",
        ),
    )
