"""P1 carrier tracking adapter port returning normalized observed milestones (FR-25, TC-24)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol

from app.core.config import Settings


@dataclass(frozen=True, slots=True)
class ObservedTrackingEvent:
    """Normalized carrier milestone with explicit observed timestamps (never guessed ETA)."""

    provider_name: str
    provider_event_id: str
    event_code: str
    normalized_status: str
    location_code: str | None
    event_timezone: str
    event_timestamp: datetime
    observed_eta: datetime | None


@dataclass(frozen=True, slots=True)
class TrackingFetchResult:
    """Typed provider result distinguishing observed events from timeout/outage."""

    outcome: Literal["OK", "TIMEOUT", "UNAVAILABLE", "UNAUTHORIZED"]
    retrieved_at: datetime
    events: tuple[ObservedTrackingEvent, ...] = ()
    error_detail: str | None = None


class CarrierTrackingPort(Protocol):
    """Contract for authorized carrier tracking adapters (DCSA / IATA ONE Record style)."""

    def fetch_events(
        self,
        *,
        tenant_id: uuid.UUID,
        shipment_id: uuid.UUID,
        external_ref: str,
        mode: str,
    ) -> TrackingFetchResult: ...


class MockCarrierTrackingAdapter:
    """Deterministic synthetic tracking adapter supporting duplicate/out-of-order/timeout tests."""

    def __init__(self) -> None:
        self.forced_outcome: Literal["OK", "TIMEOUT", "UNAVAILABLE", "UNAUTHORIZED"] = "OK"
        self.scripted_events: list[ObservedTrackingEvent] = []
        self.calls: int = 0

    def fetch_events(
        self,
        *,
        tenant_id: uuid.UUID,
        shipment_id: uuid.UUID,
        external_ref: str,
        mode: str,
    ) -> TrackingFetchResult:
        _ = (tenant_id, shipment_id, mode)
        self.calls += 1
        now = datetime.now(tz=UTC)
        if self.forced_outcome == "TIMEOUT":
            return TrackingFetchResult(
                outcome="TIMEOUT",
                retrieved_at=now,
                error_detail="Carrier tracking API timed out.",
            )
        if self.forced_outcome == "UNAVAILABLE":
            return TrackingFetchResult(
                outcome="UNAVAILABLE",
                retrieved_at=now,
                error_detail="Carrier tracking endpoint unavailable.",
            )
        if self.forced_outcome == "UNAUTHORIZED":
            return TrackingFetchResult(
                outcome="UNAUTHORIZED",
                retrieved_at=now,
                error_detail="Carrier tracking API credentials unauthorized.",
            )
        if self.scripted_events:
            return TrackingFetchResult(
                outcome="OK",
                retrieved_at=now,
                events=tuple(self.scripted_events),
            )
        return TrackingFetchResult(
            outcome="OK",
            retrieved_at=now,
            events=(
                ObservedTrackingEvent(
                    provider_name="mock_dcsa_carrier",
                    provider_event_id=f"{external_ref}-evt-1",
                    event_code="DEPARTED",
                    normalized_status="in_transit",
                    location_code="DEHAM",
                    event_timezone="UTC",
                    event_timestamp=now - timedelta(hours=4),
                    observed_eta=now + timedelta(days=3),
                ),
            ),
        )


def build_carrier_tracking_adapter(settings: Settings) -> CarrierTrackingPort:
    """Resolve configured carrier tracking adapter."""
    if (
        settings.carrier_tracking_provider_mode == "mock"
        and settings.app_env in {"local", "test"}
    ):
        return MockCarrierTrackingAdapter()
    raise RuntimeError(
        f"Carrier tracking provider mode '{settings.carrier_tracking_provider_mode}' requires "
        "approved carrier API credentials in staging/production"
    )
