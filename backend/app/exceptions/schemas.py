"""Pydantic v2 schemas for operational exceptions and transition history."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ExceptionCreateIn(BaseModel):
    """Create a manual or automated operational exception record."""

    model_config = ConfigDict(extra="forbid")

    linked_type: Literal["shipment", "document", "inquiry", "quote"]
    linked_id: uuid.UUID
    kind: str = Field(min_length=2, max_length=64)
    severity: Literal["low", "medium", "high"] = "medium"
    summary: str = Field(min_length=3, max_length=500)
    evidence_json: dict[str, Any] = Field(default_factory=dict)


class ExceptionAssignIn(BaseModel):
    """Assign exception to active tenant user with optimistic concurrency."""

    model_config = ConfigDict(extra="forbid")

    assigned_to_user_id: uuid.UUID
    expected_version: int = Field(ge=1)


class ExceptionAssigneeOut(BaseModel):
    """Active member who can handle exceptions."""

    user_id: uuid.UUID
    display_name: str
    role: str


class ExceptionResolveIn(BaseModel):
    """Resolve an open/reopened exception with rationale and evidence."""

    model_config = ConfigDict(extra="forbid")

    resolution_reason: str = Field(min_length=3, max_length=500)
    resolution_evidence: dict[str, Any] = Field(default_factory=dict)
    expected_version: int = Field(ge=1)


class ExceptionReopenIn(BaseModel):
    """Reopen a resolved exception on new evidence without erasing prior history."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)
    new_evidence: dict[str, Any] = Field(default_factory=dict)
    expected_version: int = Field(ge=1)


class ExceptionOut(BaseModel):
    """Serialized exception record with append-only history."""

    id: uuid.UUID
    linked_type: str
    linked_id: uuid.UUID
    kind: str
    severity: str
    state: str
    assigned_to_user_id: uuid.UUID | None
    summary: str
    evidence_json: dict[str, Any]
    history_json: list[dict[str, Any]]
    resolution_reason: str | None
    resolved_by_user_id: uuid.UUID | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    version: int
