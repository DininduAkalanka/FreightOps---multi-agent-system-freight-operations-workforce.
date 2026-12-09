"""Strict Pydantic v2 schemas for manual shipment creation and state transitions."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ShipmentStatusLiteral = Literal[
    "planned",
    "booked",
    "in_transit",
    "arrived",
    "delivered",
    "closed",
    "cancelled",
]


class ShipmentCreateIn(BaseModel):
    """Create a manual P0 shipment linked to tenant-scoped customer and optional quote."""

    model_config = ConfigDict(extra="forbid")

    customer_id: uuid.UUID
    quote_id: uuid.UUID | None = None
    external_ref: str = Field(min_length=2, max_length=128)
    mode: Literal["air", "ocean", "road", "rail"]
    origin_code: str = Field(min_length=2, max_length=32)
    destination_code: str = Field(min_length=2, max_length=32)
    current_eta: datetime | None = None


class ShipmentUpdateIn(BaseModel):
    """Manual shipment update with optimistic version check (FR-17, TC-16)."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status: ShipmentStatusLiteral | None = None
    current_eta: datetime | None = None
    cancellation_reason: str | None = Field(default=None, min_length=3, max_length=500)


class ShipmentOut(BaseModel):
    """Serialized shipment detail."""

    id: uuid.UUID
    customer_id: uuid.UUID
    quote_id: uuid.UUID | None
    external_ref: str
    mode: str
    origin_code: str
    destination_code: str
    status: str
    current_eta: datetime | None
    owner_user_id: uuid.UUID
    cancellation_reason: str | None
    linked_document_ids: list[uuid.UUID]
    created_at: datetime
    updated_at: datetime
    version: int


class ShipmentMilestoneOut(BaseModel):
    """One manual milestone, projected from the append-only audit trail (allowlisted fields)."""

    model_config = ConfigDict(extra="forbid")

    event: Literal["created", "updated"]
    from_status: str | None
    to_status: str | None
    version: int | None
    actor_user_id: uuid.UUID | None
    recorded_at: datetime


class ShipmentHistoryOut(BaseModel):
    """Manual milestone history for one shipment, oldest first."""

    model_config = ConfigDict(extra="forbid")

    shipment_id: uuid.UUID
    milestones: list[ShipmentMilestoneOut]
    truncated: bool
