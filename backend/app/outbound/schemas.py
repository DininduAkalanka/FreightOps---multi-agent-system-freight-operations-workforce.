"""Pydantic schemas for P1 flag-gated outbound quotation dispatch (FR-26, TC-25)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class QuoteOutboundSendIn(BaseModel):
    """Explicit hash-bound outbound quotation dispatch payload."""

    model_config = ConfigDict(extra="forbid")

    recipient_email: str = Field(min_length=5, max_length=320)
    expected_payload_hash: str = Field(min_length=64, max_length=64)
    channel: Literal["email_mock", "webhook"] = "email_mock"
    subject: str | None = Field(default=None, max_length=200)


class OutboundEffectReconcileIn(BaseModel):
    """Human MFA reconciliation decision for an UNKNOWN_EFFECT frozen dispatch."""

    model_config = ConfigDict(extra="forbid")

    outcome: Literal["confirmed_sent", "confirmed_not_sent"]
    reason: str = Field(min_length=3, max_length=500)
    provider_event_id: str | None = Field(default=None, max_length=160)
    expected_version: int = Field(ge=1)


class OutboundEffectOut(BaseModel):
    """Serialized immutable outbound effect record."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    quote_id: uuid.UUID
    quote_revision_id: uuid.UUID
    approval_id: uuid.UUID
    revision: int
    payload_hash: str
    effect_hash: str
    recipient_email: str
    channel: str
    idempotency_key: str
    state: str
    provider_name: str
    provider_event_id: str | None
    error_code: str | None
    error_detail: str | None
    initiated_by_user_id: uuid.UUID
    reconciled_by_user_id: uuid.UUID | None
    reconciliation_note: str | None
    reconciled_at: datetime | None
    created_at: datetime
    updated_at: datetime
    version: int


class OutboundEffectListOut(BaseModel):
    """List response for outbound dispatch effects on a quote."""

    items: list[OutboundEffectOut]
    total: int
