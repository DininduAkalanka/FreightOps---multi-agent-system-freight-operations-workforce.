"""Strict Pydantic v2 schemas for M5 submission, review decisions, and approved export."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.quotations.schemas import QuoteLineOut


class QuoteSubmitIn(BaseModel):
    """Submit exact current quote revision into distinct-reviewer queue."""

    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=1)
    expected_version: int = Field(ge=1)
    expected_payload_hash: str | None = Field(default=None, min_length=64, max_length=64)


class ApprovalDecisionIn(BaseModel):
    """Reviewer approve/reject decision bound to exact payload hash and version."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "rejected"]
    reason: str = Field(min_length=3, max_length=500)
    expected_payload_hash: str = Field(min_length=64, max_length=64)
    expected_version: int = Field(ge=1)


class ApprovalOut(BaseModel):
    """Serialized immutable/pending approval item."""

    id: uuid.UUID
    action_type: str
    quote_id: uuid.UUID
    quote_revision_id: uuid.UUID
    revision_num: int
    payload_hash: str
    requested_by_user_id: uuid.UUID
    reviewer_id: uuid.UUID | None
    decision: str
    reason: str | None
    expires_at: datetime
    decided_at: datetime | None
    created_at: datetime
    version: int


class QuoteExportOut(BaseModel):
    """Deterministic export payload produced ONLY for non-expired approved current revisions."""

    quote_id: uuid.UUID
    revision: int
    status: str
    payload_hash: str
    approved_by_user_id: uuid.UUID
    approved_at: datetime
    expires_at: datetime
    currency: str
    subtotal: str
    total: str
    lines: list[QuoteLineOut]
    export_text: str
    outbound_send_enabled: bool = False
