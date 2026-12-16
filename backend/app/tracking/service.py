"""Carrier tracking ingestion, deduplication, out-of-order safety & stale checks (FR-25)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.dependencies import TenantContext
from app.core.config import Settings
from app.core.errors import AppProblemError
from app.integrations.tracking import CarrierTrackingPort, build_carrier_tracking_adapter
from app.shipments.models import Shipment
from app.tracking.models import TrackingEvent
from app.tracking.schemas import ShipmentTrackingTimelineOut, TrackingEventOut


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _assert_tracking_enabled(settings: Settings) -> None:
    if not settings.enable_carrier_tracking:
        raise AppProblemError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="FEATURE_DISABLED",
            title="Carrier tracking integration disabled",
            detail="P1 Carrier Tracking is disabled by policy configuration.",
        )


def _build_timeline_view(
    db: Session,
    *,
    settings: Settings,
    tenant_id: uuid.UUID,
    shipment: Shipment,
    now: datetime,
    ingested_new_count: int = 0,
    deduplicated_count: int = 0,
) -> ShipmentTrackingTimelineOut:
    events = list(
        db.scalars(
            select(TrackingEvent)
            .where(
                TrackingEvent.tenant_id == tenant_id,
                TrackingEvent.shipment_id == shipment.id,
            )
            .order_by(TrackingEvent.event_timestamp.desc(), TrackingEvent.ingested_at.desc())
        ).all()
    )

    latest_event_at = _as_utc(events[0].event_timestamp) if events else None
    last_as_of_at = (
        max(_as_utc(ev.ingested_at) for ev in events) if events else None
    )
    suggested_status = events[0].normalized_status if events else None

    # Use ONLY observed ETA from the chronologically latest milestone that provides one.
    observed_eta: datetime | None = None
    for ev in events:
        if ev.observed_eta is not None:
            observed_eta = _as_utc(ev.observed_eta)
            break

    threshold = timedelta(hours=settings.tracking_stale_threshold_hours)
    if latest_event_at is None:
        is_stale = True
        stale_reason: str | None = "No observed tracking events received yet."
    elif (now - latest_event_at) > threshold:
        is_stale = True
        stale_reason = (
            f"Latest observed event is older than {settings.tracking_stale_threshold_hours}h."
        )
    else:
        is_stale = False
        stale_reason = None

    return ShipmentTrackingTimelineOut(
        shipment_id=shipment.id,
        external_ref=shipment.external_ref,
        latest_event_at=latest_event_at,
        last_as_of_at=last_as_of_at,
        observed_eta=observed_eta,
        suggested_status=suggested_status,
        is_stale=is_stale,
        stale_threshold_hours=settings.tracking_stale_threshold_hours,
        stale_reason=stale_reason,
        events=[
            TrackingEventOut(
                id=ev.id,
                shipment_id=ev.shipment_id,
                provider_name=ev.provider_name,
                provider_event_id=ev.provider_event_id,
                event_code=ev.event_code,
                normalized_status=ev.normalized_status,
                location_code=ev.location_code,
                event_timezone=ev.event_timezone,
                event_timestamp=_as_utc(ev.event_timestamp),
                ingested_at=_as_utc(ev.ingested_at),
                observed_eta=_as_utc(ev.observed_eta) if ev.observed_eta else None,
            )
            for ev in events
        ],
        ingested_new_count=ingested_new_count,
        deduplicated_count=deduplicated_count,
    )


def sync_shipment_tracking(
    db: Session,
    *,
    settings: Settings,
    shipment_id: uuid.UUID,
    ctx: TenantContext | None = None,
    tenant_id: uuid.UUID | None = None,
    actor_user_id: uuid.UUID | None = None,
    adapter: CarrierTrackingPort | None = None,
    now_override: datetime | None = None,
    correlation_id: str | None = None,
    commit: bool = True,
) -> ShipmentTrackingTimelineOut:
    """Ingest normalized tracking milestones idempotently without ever guessing ETA."""
    _assert_tracking_enabled(settings)
    effective_tenant_id = ctx.tenant_id if ctx is not None else tenant_id
    if effective_tenant_id is None:
        raise ValueError("sync_shipment_tracking requires ctx or tenant_id")
    effective_actor_id = ctx.user.id if ctx is not None else actor_user_id
    actor_kind = "user" if effective_actor_id is not None else "system"
    actor_id_str = (
        str(effective_actor_id) if effective_actor_id is not None else "worker-p1-tracking"
    )

    shipment = db.scalar(
        select(Shipment).where(
            Shipment.tenant_id == effective_tenant_id,
            Shipment.id == shipment_id,
        )
    )
    if shipment is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="SHIPMENT_NOT_FOUND",
            title="Shipment not found",
            detail="No shipment exists in this tenant with that identifier.",
        )

    active_adapter = adapter or build_carrier_tracking_adapter(settings)
    result = active_adapter.fetch_events(
        tenant_id=effective_tenant_id,
        shipment_id=shipment.id,
        external_ref=shipment.external_ref,
        mode=shipment.mode,
    )

    if result.outcome == "TIMEOUT":
        record_audit_event(
            db,
            tenant_id=effective_tenant_id,
            actor_kind="system",
            actor_id="carrier_tracking",
            action="tracking.sync_timeout",
            resource_type="shipment",
            resource_id=str(shipment.id),
            policy_result="degraded",
            delta={"error": result.error_detail},
            correlation_id=correlation_id,
        )
        if commit:
            db.commit()
        else:
            db.flush()
        raise AppProblemError(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            code="TRACKING_PROVIDER_TIMEOUT",
            title="Carrier tracking provider timed out",
            detail=result.error_detail or "Tracking request timed out; prior events preserved.",
        )
    if result.outcome == "UNAUTHORIZED":
        raise AppProblemError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="TRACKING_UNAUTHORIZED",
            title="Carrier tracking credentials unauthorized",
            detail=result.error_detail or "Carrier credentials rejected.",
        )
    if result.outcome == "UNAVAILABLE":
        raise AppProblemError(
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="TRACKING_PROVIDER_UNAVAILABLE",
            title="Carrier tracking provider unavailable",
            detail=result.error_detail or "Carrier tracking endpoint unavailable.",
        )

    # Locked only now, after the provider call, so copies of a sync store each event once.
    db.refresh(shipment, with_for_update=True)
    ingested = 0
    deduplicated = 0
    seen_keys: set[tuple[str, str]] = set()
    for ev in result.events:
        dedupe_key = (ev.provider_name, ev.provider_event_id)
        if dedupe_key in seen_keys:
            deduplicated += 1
            continue
        seen_keys.add(dedupe_key)

        existing = db.scalar(
            select(TrackingEvent).where(
                TrackingEvent.tenant_id == effective_tenant_id,
                TrackingEvent.shipment_id == shipment.id,
                TrackingEvent.provider_name == ev.provider_name,
                TrackingEvent.provider_event_id == ev.provider_event_id,
            )
        )
        if existing is not None:
            deduplicated += 1
            continue

        db.add(
            TrackingEvent(
                tenant_id=effective_tenant_id,
                id=uuid.uuid4(),
                shipment_id=shipment.id,
                provider_name=ev.provider_name,
                provider_event_id=ev.provider_event_id,
                event_code=ev.event_code,
                normalized_status=ev.normalized_status,
                location_code=ev.location_code,
                event_timezone=ev.event_timezone,
                event_timestamp=_as_utc(ev.event_timestamp),
                ingested_at=_as_utc(result.retrieved_at),
                observed_eta=_as_utc(ev.observed_eta) if ev.observed_eta else None,
                raw_payload_json={
                    "provider_name": ev.provider_name,
                    "provider_event_id": ev.provider_event_id,
                    "event_code": ev.event_code,
                    "location_code": ev.location_code,
                    "event_timestamp": _as_utc(ev.event_timestamp).isoformat(),
                    "observed_eta": (
                        _as_utc(ev.observed_eta).isoformat() if ev.observed_eta else None
                    ),
                },
            )
        )
        ingested += 1

    db.flush()
    now = now_override or datetime.now(tz=UTC)
    timeline = _build_timeline_view(
        db,
        settings=settings,
        tenant_id=effective_tenant_id,
        shipment=shipment,
        now=now,
        ingested_new_count=ingested,
        deduplicated_count=deduplicated,
    )
    # Never overwrite observed ETA with None/guessed text; update only when latest exists.
    if timeline.observed_eta is not None:
        shipment.current_eta = timeline.observed_eta

    record_audit_event(
        db,
        tenant_id=effective_tenant_id,
        actor_kind=actor_kind,
        actor_id=actor_id_str,
        action="tracking.synced",
        resource_type="shipment",
        resource_id=str(shipment.id),
        policy_result="allowed",
        delta={"ingested": ingested, "deduplicated": deduplicated, "is_stale": timeline.is_stale},
        correlation_id=correlation_id,
    )
    if commit:
        db.commit()
    else:
        db.flush()
    return timeline


def get_shipment_tracking(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
    shipment_id: uuid.UUID,
    now_override: datetime | None = None,
) -> ShipmentTrackingTimelineOut:
    """Return observed tracking timeline and stale telemetry for an authorized shipment."""
    _assert_tracking_enabled(settings)
    shipment = db.scalar(
        select(Shipment).where(
            Shipment.tenant_id == ctx.tenant_id,
            Shipment.id == shipment_id,
        )
    )
    if shipment is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="SHIPMENT_NOT_FOUND",
            title="Shipment not found",
            detail="No shipment exists in this tenant with that identifier.",
        )
    return _build_timeline_view(
        db,
        settings=settings,
        tenant_id=ctx.tenant_id,
        shipment=shipment,
        now=now_override or datetime.now(tz=UTC),
    )
