"""Strict Pydantic v2 schemas for M4 pricing rules, rate CSV import, and version publishing."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.rates.rule_config import check_rule_config


class PricingRuleCreateIn(BaseModel):
    """Propose a versioned pricing/volumetric/FX/tax rule for the active tenant."""

    model_config = ConfigDict(extra="forbid")

    rule_ref: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9_.\-]+$")
    rule_version: str = Field(default="1.0.0", min_length=1, max_length=32)
    rule_kind: Literal["volumetric", "surcharge", "fx", "tax"]
    config_json: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_config(self) -> PricingRuleCreateIn:
        check_rule_config(self.rule_kind, self.config_json)
        return self


class PricingRuleOut(BaseModel):
    """Serialized versioned pricing rule."""

    id: uuid.UUID
    rule_ref: str
    rule_version: str
    rule_kind: str
    status: str
    config_json: dict[str, Any]
    created_by_user_id: uuid.UUID
    approved_by_user_id: uuid.UUID | None
    created_at: datetime


class RateCsvImportIn(BaseModel):
    """Validated rate CSV import request creating an atomic draft RateVersion (FR-11)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=160)
    csv_content: str = Field(min_length=10, max_length=2_000_000)
    source_object_id: uuid.UUID | None = None
    mapping_version: str = Field(default="csv-v1", max_length=32)


class RateVersionPublishIn(BaseModel):
    """Distinct reviewer approval payload binding exact version (FR-11, SEC-08)."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)


class RateRowOut(BaseModel):
    """Serialized normalized rate tier."""

    id: uuid.UUID
    rate_ref: str
    carrier_ref: str
    mode: str
    origin_namespace: str
    origin_code: str
    destination_namespace: str
    destination_code: str
    service: str
    basis: str
    min_qty: str
    max_qty: str
    currency: str
    unit_amount: str
    minimum_charge: str
    effective_from: date
    effective_to: date
    priority: int
    surcharge_rule_ref: str | None
    volumetric_divisor_ref: str | None


class RateVersionSummaryOut(BaseModel):
    """Cursor-paginated rate version summary."""

    id: uuid.UUID
    name: str
    status: str
    content_hash: str
    mapping_version: str
    row_count: int
    created_by_user_id: uuid.UUID
    approved_by_user_id: uuid.UUID | None
    approved_at: datetime | None
    created_at: datetime
    version: int


class RateVersionOut(BaseModel):
    """Full rate version with normalized rows."""

    id: uuid.UUID
    name: str
    status: str
    content_hash: str
    mapping_version: str
    source_object_id: uuid.UUID | None
    created_by_user_id: uuid.UUID
    approved_by_user_id: uuid.UUID | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    version: int
    rows: list[RateRowOut]
