"""Strict Pydantic v2 schemas for M4 quotation drafting and recalculation."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class QuoteCreateIn(BaseModel):
    """Create a deterministic quotation (or fact-based clarification draft) from an inquiry."""

    model_config = ConfigDict(extra="forbid")

    inquiry_id: uuid.UUID
    inquiry_revision: int = Field(ge=1)
    rate_version_id: uuid.UUID | None = None
    rate_row_id: uuid.UUID | None = None
    fx_rule_ref: str | None = Field(default=None, max_length=64)
    service: str = Field(default="STANDARD", min_length=1, max_length=64)
    currency: str = Field(default="USD", min_length=3, max_length=8)
    valid_days: int = Field(default=14, ge=1, le=90)
    allow_clarification_draft: bool = False


class QuoteRecalculateIn(BaseModel):
    """Recalculate quote into a new immutable revision with optimistic locking."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    inquiry_revision: int | None = Field(default=None, ge=1)
    rate_version_id: uuid.UUID | None = None
    rate_row_id: uuid.UUID | None = None
    fx_rule_ref: str | None = Field(default=None, max_length=64)
    service: str | None = Field(default=None, min_length=1, max_length=64)
    currency: str | None = Field(default=None, min_length=3, max_length=8)
    valid_days: int = Field(default=14, ge=1, le=90)
    allow_clarification_draft: bool = False


class QuoteLineOut(BaseModel):
    """Serialized itemized charge line on a QuoteRevision."""

    id: uuid.UUID
    line_order: int
    charge_code: str
    description: str
    basis: str
    quantity: str
    unit_price: str
    amount: str
    currency: str
    source_rate_row_id: uuid.UUID | None


class QuoteRevisionOut(BaseModel):
    """Serialized immutable quote revision."""

    id: uuid.UUID
    revision: int
    inquiry_revision: int
    rate_version_id: uuid.UUID | None
    status: str
    input_snapshot: dict[str, Any]
    rule_version: str
    currency: str
    subtotal: str
    total: str
    expires_at: datetime
    payload_hash: str
    draft_text: str
    created_by_user_id: uuid.UUID
    created_at: datetime
    lines: list[QuoteLineOut]


class QuoteSummaryOut(BaseModel):
    """Cursor-paginated quote listing summary."""

    id: uuid.UUID
    inquiry_id: uuid.UUID
    status: str
    current_revision: int
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    version: int


class QuoteDetailOut(BaseModel):
    """Full quote details including all immutable revisions and charge lines."""

    id: uuid.UUID
    inquiry_id: uuid.UUID
    status: str
    current_revision: int
    created_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    version: int
    revisions: list[QuoteRevisionOut]
