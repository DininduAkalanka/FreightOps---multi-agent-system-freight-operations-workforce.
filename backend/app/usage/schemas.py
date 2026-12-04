"""Pydantic v2 schemas for M6 AI usage metering, quotas, and dashboard analytics."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class QuotaUpdateIn(BaseModel):
    """Update monthly AI usage cap for the active tenant."""

    model_config = ConfigDict(extra="forbid")

    monthly_ai_limit: int = Field(ge=0, le=1_000_000)


class UsageEventOut(BaseModel):
    """Serialized deduplicated usage event."""

    id: uuid.UUID
    source_event_id: str
    metric: str
    amount: int
    period_ym: str
    created_at: datetime


class UsageSummaryOut(BaseModel):
    """Tenant usage totals and active cap."""

    period_ym: str
    monthly_ai_limit: int
    used_this_period: int
    remaining_this_period: int
    quota_exceeded: bool
    events: list[UsageEventOut]


class DashboardMetricsOut(BaseModel):
    """Reproducible tenant-scoped operational analytics (FR-19, TC-18; zero invented savings)."""

    emails_total: int
    inquiries_by_status: dict[str, int]
    quotes_by_status: dict[str, int]
    shipments_by_status: dict[str, int]
    open_exceptions: int
    avg_inquiry_to_quote_seconds: float | None
    usage_period_ym: str
    usage_period_total: int
