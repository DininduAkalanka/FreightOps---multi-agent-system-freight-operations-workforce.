"""Strict Pydantic v2 schemas for memberships, invitations, and inbound aliases."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.organizations.models import ALLOWED_ROLES


def _normalize_email(raw: str) -> str:
    cleaned = raw.strip().lower()
    local, sep, domain = cleaned.partition("@")
    if not sep or not local or "." not in domain or " " in cleaned:
        raise ValueError("Must be a valid email address")
    return cleaned


class MembershipOut(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    role: str
    status: str
    created_at: datetime
    version: int


class TenantMemberDetailOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    display_name: str
    role: str
    status: str
    created_at: datetime
    version: int


class MembershipRoleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["tenant_admin", "coordinator", "pricing_officer", "reviewer", "manager"]
    expected_version: int = Field(ge=1)


class InvitationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=5, max_length=320)
    role: Literal["tenant_admin", "coordinator", "pricing_officer", "reviewer", "manager"]
    expires_in_hours: int = Field(default=72, ge=1, le=336)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return _normalize_email(v)

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        if v not in ALLOWED_ROLES:
            raise ValueError("Unsupported role")
        return v


class InvitationOut(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    email: str
    role: str
    status: str
    invited_by_membership_id: uuid.UUID
    expires_at: datetime
    created_at: datetime


class InboundAliasCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alias_address: str = Field(min_length=5, max_length=320)
    provider: Literal["mock_forwarding", "postmark", "ses", "mailgun"] = "mock_forwarding"
    provider_account_binding: str = Field(min_length=2, max_length=128)

    @field_validator("alias_address")
    @classmethod
    def validate_alias(cls, v: str) -> str:
        return _normalize_email(v)


class InboundAliasOut(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    alias_address: str
    provider: str
    provider_account_binding: str
    enabled: bool
    verified_at: datetime | None
    created_at: datetime
    version: int
