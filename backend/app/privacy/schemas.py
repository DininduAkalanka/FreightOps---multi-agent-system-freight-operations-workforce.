"""Strict Pydantic v2 schemas for M7 privacy export, deletion requests, and reconcile."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class PrivacyExportCreateIn(BaseModel):
    """Initiate a tenant-scoped redacted data export."""

    model_config = ConfigDict(extra="forbid")

    expires_in_days: int = Field(default=7, ge=1, le=30)


class PrivacyExportOut(BaseModel):
    """Serialized tenant-scoped export bundle & metadata."""

    id: uuid.UUID
    status: str
    record_counts: dict[str, int]
    bundle_sha256: str
    expires_at: datetime
    created_at: datetime
    records: dict[str, list[dict[str, Any]]] | None = None


class DeletionRequestCreateIn(BaseModel):
    """Submit a tenant-scoped deletion request (honors legal holds)."""

    model_config = ConfigDict(extra="forbid")

    subject_type: Literal["email", "customer", "document"]
    subject_id: uuid.UUID
    legal_basis: str = Field(min_length=3, max_length=128)
    legal_hold: bool = False
    hold_reason: str | None = Field(default=None, max_length=500)


class DeletionRequestExecuteIn(BaseModel):
    """Execute a pending deletion request (blocked if legal hold is active)."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)


class DeletionRequestOut(BaseModel):
    """Serialized deletion request status."""

    id: uuid.UUID
    subject_type: str
    subject_id: uuid.UUID
    legal_basis: str
    legal_hold: bool
    hold_reason: str | None
    status: str
    requested_by_user_id: uuid.UUID
    approved_by_user_id: uuid.UUID | None
    executed_at: datetime | None
    created_at: datetime
    version: int


class TombstoneReconcileOut(BaseModel):
    """Result of re-applying active deletion tombstones (e.g. after DB restore)."""

    tombstones_checked: int
    records_rescrubbed: int
