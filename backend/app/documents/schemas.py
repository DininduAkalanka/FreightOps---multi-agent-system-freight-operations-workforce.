"""Strict Pydantic schemas for quarantined document registration and inspection."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DocumentScanStateFilter = Literal["registered", "clean", "blocked"]
"""Scan states a document list may be filtered by."""


class DocumentRegisterIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=255)
    declared_mime: str = Field(min_length=3, max_length=128)
    expected_bytes: int = Field(ge=1)
    email_id: uuid.UUID | None = None


class DocumentRegisterOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: uuid.UUID
    object_id: uuid.UUID
    parse_status: str
    upload_token: str


class DocumentOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    tenant_id: uuid.UUID
    object_id: uuid.UUID
    email_id: uuid.UUID | None
    shipment_id: uuid.UUID | None
    filename: str
    doc_type: str
    revision: int
    parse_status: str
    scan_state: str
    scan_reason: str | None
    detected_mime: str
    size_bytes: int
    sha256: str
    created_at: datetime
    version: int
