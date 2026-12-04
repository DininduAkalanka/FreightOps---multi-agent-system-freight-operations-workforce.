"""SQLAlchemy models for quarantined stored objects and documents (M2)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class StoredObject(Base):
    """Quarantined raw object metadata in private object storage (SEC-04, SEC-06)."""

    __tablename__ = "stored_objects"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), default=uuid.uuid4, nullable=False)
    object_key: Mapped[str] = mapped_column(String(255), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    declared_mime: Mapped[str] = mapped_column(String(128), nullable=False)
    detected_mime: Mapped[str] = mapped_column(String(128), nullable=False)
    scan_state: Mapped[str] = mapped_column(String(32), nullable=False, default="quarantined")
    scan_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    retention_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(tz=UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        onupdate=lambda: datetime.now(tz=UTC),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __table_args__ = (
        PrimaryKeyConstraint("tenant_id", "id", name="pk_stored_objects"),
        UniqueConstraint("tenant_id", "object_key", name="uq_stored_objects_tenant_key"),
    )


class Document(Base):
    """Tenant-scoped document record linked to a quarantined stored object."""

    __tablename__ = "documents"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), default=uuid.uuid4, nullable=False)
    object_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    email_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    shipment_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(64), nullable=False, default="unknown")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    parse_status: Mapped[str] = mapped_column(String(32), nullable=False, default="quarantined")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(tz=UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        onupdate=lambda: datetime.now(tz=UTC),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __table_args__ = (
        PrimaryKeyConstraint("tenant_id", "id", name="pk_documents"),
        ForeignKeyConstraint(
            ["tenant_id", "object_id"],
            ["stored_objects.tenant_id", "stored_objects.id"],
            name="fk_documents_stored_object",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "email_id"],
            ["emails.tenant_id", "emails.id"],
            name="fk_documents_email",
            ondelete="RESTRICT",
        ),
    )


class DocumentExtraction(Base):
    """Structured logistics document extraction record with page/quote evidence (FR-09)."""

    __tablename__ = "document_extractions"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), default=uuid.uuid4, nullable=False)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(64), nullable=False)
    external_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    origin_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    destination_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    gross_weight: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    net_weight: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    weight_unit: Mapped[str | None] = mapped_column(String(16), nullable=True)
    package_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    total_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    match_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unmatched")
    evidence_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
        default=list,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(tz=UTC), nullable=False
    )

    __table_args__ = (
        PrimaryKeyConstraint("tenant_id", "id", name="pk_document_extractions"),
        ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["documents.tenant_id", "documents.id"],
            name="fk_doc_extractions_doc",
            ondelete="CASCADE",
        ),
    )
