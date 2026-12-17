"""Pydantic schemas for native OAuth mailbox connectors (FR-24, TC-23)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.integrations.native_mail import MailProvider


class MailOAuthStartIn(BaseModel):
    """Initiate least-privilege OAuth consent flow for a tenant operations mailbox."""

    model_config = ConfigDict(extra="forbid")

    provider: MailProvider
    mailbox_address: str = Field(min_length=5, max_length=320)
    account_binding: str = Field(min_length=2, max_length=128)
    scopes: list[str] = Field(min_length=1)


class MailOAuthStartOut(BaseModel):
    """OAuth authorization initiation payload with state binding token."""

    connection_id: uuid.UUID
    provider: str
    mailbox_address: str
    account_binding: str
    granted_scopes: list[str]
    status: str
    state: str
    authorization_url: str


class MailOAuthCallbackIn(BaseModel):
    """Complete OAuth consent exchange with exact state and account binding check."""

    model_config = ConfigDict(extra="forbid")

    state: str = Field(min_length=8, max_length=256)
    code: str = Field(min_length=3, max_length=256)
    account_binding: str = Field(min_length=2, max_length=128)


class MailOAuthRevokeIn(BaseModel):
    """Revoke active OAuth mailbox token immediately."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=300)


class MailOAuthConnectionOut(BaseModel):
    """Sanitized OAuth mailbox connection summary (never exposes tokens)."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    provider: str
    mailbox_address: str
    account_binding: str
    granted_scopes: list[str]
    status: str
    has_encrypted_token: bool
    last_synced_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime
    updated_at: datetime
    version: int


class MailOAuthConnectionListOut(BaseModel):
    """List of tenant OAuth mailbox connections."""

    items: list[MailOAuthConnectionOut]
    total: int


class NativeMailSyncOut(BaseModel):
    """Outcome summary from syncing messages via an active OAuth mailbox connection."""

    connection_id: uuid.UUID
    fetched_count: int
    ingested_count: int
    deduplicated_count: int
    synced_at: datetime
