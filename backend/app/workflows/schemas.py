"""Strict Pydantic schemas for durable job status and safe operator replay."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class JobEnqueueIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow_type: Literal[
        "email_intake",
        "native_mail_sync",
        "tracking_refresh",
        "knowledge_embedding_refresh",
    ]
    subject_id: uuid.UUID
    max_attempts: int = Field(default=3, ge=1, le=5)


class JobOut(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    workflow_type: str
    subject_id: uuid.UUID
    stage: str
    attempts: int
    max_attempts: int
    next_run_at: datetime
    lease_owner: str | None
    lease_until: datetime | None
    fencing_token: int
    last_error_code: str | None
    correlation_id: str
    created_at: datetime
    updated_at: datetime
    version: int
