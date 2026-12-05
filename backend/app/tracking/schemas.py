"""Pydantic schemas for observed carrier tracking timelines & stale detection (FR-25)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class TrackingEventOut(BaseModel):
    """Normalized observed carrier milestone preserving source and as-of timestamps."""

    id: uuid.UUID
    shipment_id: uuid.UUID
    provider_name: str
    provider_event_id: str
    event_code: str
    normalized_status: str
    location_code: str | None
    event_timezone: str
    event_timestamp: datetime
    ingested_at: datetime
    observed_eta: datetime | None


class ShipmentTrackingTimelineOut(BaseModel):
    """Chronological shipment tracking view with explicit stale-data telemetry."""

    shipment_id: uuid.UUID
    external_ref: str
    latest_event_at: datetime | None
    last_as_of_at: datetime | None
    observed_eta: datetime | None
    suggested_status: str | None
    is_stale: bool
    stale_threshold_hours: int
    stale_reason: str | None
    events: list[TrackingEventOut]
    ingested_new_count: int = 0
    deduplicated_count: int = 0
