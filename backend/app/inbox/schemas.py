"""Strict Pydantic schemas for inbox webhook ingestion and inbox API responses."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class WebhookAttachmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=255)
    declared_mime: str = Field(min_length=3, max_length=128)
    content_base64: str = Field(min_length=1, max_length=30 * 1024 * 1024)


class SignedEmailWebhookIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_event_id: str = Field(min_length=1, max_length=255)
    account_id: str = Field(min_length=1, max_length=128)
    message_id: str = Field(min_length=1, max_length=512)
    recipient_alias: str = Field(min_length=5, max_length=320)
    sender: str = Field(min_length=5, max_length=320)
    subject: str = Field(min_length=1, max_length=500)
    received_at: datetime
    text_body: str = Field(default="", max_length=200000)
    html_body: str = Field(default="", max_length=200000)
    attachments: list[WebhookAttachmentIn] = Field(default_factory=list, max_length=25)


class WebhookAckOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email_id: uuid.UUID
    job_id: uuid.UUID
    deduplicated: bool
    scan_state: str
    blocked_attachments: int


class EmailSummaryOut(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    provider: str
    sender: str
    recipient_alias: str
    subject: str
    classification: str
    scan_state: str
    received_at: datetime
    created_at: datetime


class EmailAttachmentSummaryOut(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: uuid.UUID
    filename: str
    doc_type: str
    parse_status: str


class EmailDetailOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    tenant_id: uuid.UUID
    provider: str
    message_id: str
    sender: str
    recipient_alias: str
    subject: str
    sanitized_text_preview: str
    classification: str
    scan_state: str
    received_at: datetime
    attachments: list[EmailAttachmentSummaryOut]
