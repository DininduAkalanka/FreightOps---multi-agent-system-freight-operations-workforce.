"""SQLAlchemy model for ingested operations emails (M2)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Email(Base):
    """Ingested email persisted durably with sanitized preview and raw object pointer."""

    __tablename__ = "emails"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), default=uuid.uuid4, nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    account_id: Mapped[str] = mapped_column(String(128), nullable=False)
    provider_event_id: Mapped[str] = mapped_column(String(255), nullable=False)
    message_id: Mapped[str] = mapped_column(String(512), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sender: Mapped[str] = mapped_column(String(320), nullable=False)
    recipient_alias: Mapped[str] = mapped_column(String(320), nullable=False)
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    sanitized_text_preview: Mapped[str] = mapped_column(Text, nullable=False)
    raw_object_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    classification: Mapped[str] = mapped_column(String(64), nullable=False, default="pending")
    scan_state: Mapped[str] = mapped_column(String(32), nullable=False, default="quarantined")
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
        PrimaryKeyConstraint("tenant_id", "id", name="pk_emails"),
        UniqueConstraint(
            "tenant_id",
            "provider",
            "account_id",
            "provider_event_id",
            name="uq_emails_provider_dedupe",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "raw_object_id"],
            ["stored_objects.tenant_id", "stored_objects.id"],
            name="fk_emails_raw_object",
            ondelete="RESTRICT",
        ),
    )
