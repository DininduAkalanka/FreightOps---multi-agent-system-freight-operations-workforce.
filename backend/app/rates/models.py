"""Approved rate versions, rate bands, and versioned pricing rules (M4)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Date,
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


class PricingRule(Base):
    """Versioned surcharge, volumetric divisor, FX, or tax rule per tenant."""

    __tablename__ = "pricing_rules"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), default=uuid.uuid4, nullable=False)
    rule_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    rule_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="approved")
    config_json: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
        default=dict,
    )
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
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(tz=UTC), nullable=False
    )

    __table_args__ = (
        PrimaryKeyConstraint("tenant_id", "id", name="pk_pricing_rules"),
        UniqueConstraint(
            "tenant_id", "rule_ref", "rule_version", name="uq_pricing_rules_ref_ver"
        ),
    )


class RateVersion(Base):
    """Versioned rate table imported via CSV and approved by a distinct reviewer (FR-11)."""

    __tablename__ = "rate_versions"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), default=uuid.uuid4, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    source_object_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    mapping_version: Mapped[str] = mapped_column(String(32), nullable=False, default="csv-v1")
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
        PrimaryKeyConstraint("tenant_id", "id", name="pk_rate_versions"),
        ForeignKeyConstraint(
            ["tenant_id", "source_object_id"],
            ["stored_objects.tenant_id", "stored_objects.id"],
            name="fk_rate_versions_source_object",
            ondelete="RESTRICT",
        ),
    )


class RateRow(Base):
    """Normalized carrier/lane pricing tier inside an approved or draft RateVersion."""

    __tablename__ = "rate_rows"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), default=uuid.uuid4, nullable=False)
    rate_version_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    rate_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    carrier_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    origin_namespace: Mapped[str] = mapped_column(String(32), nullable=False)
    origin_code: Mapped[str] = mapped_column(String(32), nullable=False)
    destination_namespace: Mapped[str] = mapped_column(String(32), nullable=False)
    destination_code: Mapped[str] = mapped_column(String(32), nullable=False)
    service: Mapped[str] = mapped_column(String(64), nullable=False)
    basis: Mapped[str] = mapped_column(String(32), nullable=False)
    min_qty: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    max_qty: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    unit_amount: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    minimum_charge: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date] = mapped_column(Date, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    surcharge_rule_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    volumetric_divisor_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(tz=UTC), nullable=False
    )

    __table_args__ = (
        PrimaryKeyConstraint("tenant_id", "id", name="pk_rate_rows"),
        ForeignKeyConstraint(
            ["tenant_id", "rate_version_id"],
            ["rate_versions.tenant_id", "rate_versions.id"],
            name="fk_rate_rows_version",
            ondelete="CASCADE",
        ),
    )
