"""FastAPI routes for P1 carrier tracking ingestion and timelines (FR-25, TC-24)."""

from __future__ import annotations

import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.auth.dependencies import TenantContext, get_db, get_settings_dep, require_roles
from app.core.config import Settings
from app.integrations.tracking import CarrierTrackingPort
from app.tracking.schemas import ShipmentTrackingTimelineOut
from app.tracking.service import get_shipment_tracking, sync_shipment_tracking

router = APIRouter(tags=["carrier-tracking"])


def _optional_tracking_adapter(request: Request) -> CarrierTrackingPort | None:
    return cast(
        CarrierTrackingPort | None,
        getattr(request.app.state, "carrier_tracking_adapter", None),
    )


@router.post(
    "/shipments/{shipment_id}/tracking/sync",
    response_model=ShipmentTrackingTimelineOut,
)
def sync_shipment_tracking_endpoint(
    shipment_id: uuid.UUID,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_roles("coordinator", "manager", "pricing_officer", "reviewer")),
    ],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> ShipmentTrackingTimelineOut:
    """Sync observed carrier tracking milestones idempotently into timeline."""
    return sync_shipment_tracking(
        db,
        settings=settings,
        ctx=ctx,
        shipment_id=shipment_id,
        adapter=_optional_tracking_adapter(request),
        correlation_id=getattr(request.state, "trace_id", None),
    )


@router.get(
    "/shipments/{shipment_id}/tracking",
    response_model=ShipmentTrackingTimelineOut,
)
def get_shipment_tracking_endpoint(
    shipment_id: uuid.UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_roles("coordinator", "manager", "pricing_officer", "reviewer")),
    ],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> ShipmentTrackingTimelineOut:
    """Return observed tracking timeline, source as-of timestamp, and stale flags."""
    return get_shipment_tracking(
        db,
        settings=settings,
        ctx=ctx,
        shipment_id=shipment_id,
    )
