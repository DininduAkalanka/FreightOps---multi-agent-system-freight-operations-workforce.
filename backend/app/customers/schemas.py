"""Pydantic v2 schemas for tenant-scoped customer records."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CustomerCreateIn(BaseModel):
    """Create a tenant-scoped customer master record."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=200)
    external_ref: str = Field(min_length=1, max_length=128)
    contact_email: str = Field(
        min_length=5, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    )
    contact_name: str | None = Field(default=None, max_length=200)


class CustomerOut(BaseModel):
    """Serialized customer record."""

    id: uuid.UUID
    name: str
    external_ref: str
    contact_email: str
    contact_name: str | None
    status: str
    created_at: datetime
    updated_at: datetime
    version: int
