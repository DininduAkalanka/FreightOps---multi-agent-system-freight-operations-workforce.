"""Deduplicated AI usage metering, quota enforcement, and metrics aggregation (FR-19, FR-23)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.core.errors import AppProblemError
from app.core.logging import pseudonymize_tenant_id
from app.core.telemetry import telemetry_registry
from app.exceptions.models import ExceptionRecord
from app.inbox.models import Email
from app.inquiries.models import Inquiry
from app.quotations.models import Quote
from app.shipments.models import Shipment
from app.usage.models import TenantQuota, UsageEvent
from app.usage.schemas import DashboardMetricsOut, UsageEventOut, UsageSummaryOut

DEFAULT_MONTHLY_AI_LIMIT = 100


@dataclass(frozen=True, slots=True)
class UsageReservationResult:
    """Outcome of idempotent usage reservation."""

    event_id: uuid.UUID
    deduplicated: bool
    used_this_period: int
    monthly_ai_limit: int


def _current_period_ym(now: datetime | None = None) -> str:
    ts = now or datetime.now(tz=UTC)
    return ts.strftime("%Y-%m")


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def get_tenant_ai_limit(db: Session, *, tenant_id: uuid.UUID) -> int:
    """Return configured monthly AI limit or default limit if unset."""
    row = db.scalar(select(TenantQuota).where(TenantQuota.tenant_id == tenant_id))
    return row.monthly_ai_limit if row is not None else DEFAULT_MONTHLY_AI_LIMIT


def reserve_usage_event(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    source_event_id: str,
    metric: str,
    amount: int = 1,
    correlation_id: str | None = None,
) -> UsageReservationResult:
    """Atomically meter usage once per source_event_id and enforce tenant AI quota cap."""
    period_ym = _current_period_ym()
    limit = get_tenant_ai_limit(db, tenant_id=tenant_id)

    existing = db.scalar(
        select(UsageEvent).where(
            UsageEvent.tenant_id == tenant_id,
            UsageEvent.metric == metric,
            UsageEvent.source_event_id == source_event_id,
        )
    )
    used_total = int(
        db.scalar(
            select(func.coalesce(func.sum(UsageEvent.amount), 0)).where(
                UsageEvent.tenant_id == tenant_id,
                UsageEvent.period_ym == period_ym,
            )
        )
        or 0
    )
    if existing is not None:
        return UsageReservationResult(
            event_id=existing.id,
            deduplicated=True,
            used_this_period=used_total,
            monthly_ai_limit=limit,
        )

    if used_total + amount > limit:
        record_audit_event(
            db,
            tenant_id=tenant_id,
            actor_kind="system",
            actor_id="quota-enforcer",
            action="usage.quota_exceeded",
            resource_type="tenant_quota",
            resource_id=str(tenant_id),
            policy_result="denied",
            delta={
                "metric": metric,
                "used": used_total,
                "limit": limit,
                "source_event_id": source_event_id,
            },
            correlation_id=correlation_id,
        )
        db.commit()
        raise AppProblemError(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="AI_QUOTA_EXCEEDED",
            title="Tenant AI monthly quota exhausted",
            detail=(
                f"Monthly AI quota ({limit}) reached; AI extraction is paused while "
                "manual workflows remain available."
            ),
        )

    evt = UsageEvent(
        tenant_id=tenant_id,
        source_event_id=source_event_id,
        metric=metric,
        amount=amount,
        period_ym=period_ym,
    )
    try:
        with db.begin_nested():
            db.add(evt)
            db.flush()
    except IntegrityError:
        dup = db.scalar(
            select(UsageEvent).where(
                UsageEvent.tenant_id == tenant_id,
                UsageEvent.metric == metric,
                UsageEvent.source_event_id == source_event_id,
            )
        )
        if dup is not None:
            return UsageReservationResult(
                event_id=dup.id,
                deduplicated=True,
                used_this_period=used_total,
                monthly_ai_limit=limit,
            )
        raise

    res_used = used_total + amount
    telemetry_registry.set_tenant_ai_quota(
        tenant_pseudonym=pseudonymize_tenant_id(tenant_id),
        used=res_used,
        limit=limit,
    )
    return UsageReservationResult(
        event_id=evt.id,
        deduplicated=False,
        used_this_period=res_used,
        monthly_ai_limit=limit,
    )


def get_usage_summary(db: Session, *, tenant_id: uuid.UUID) -> UsageSummaryOut:
    """Return current monthly usage totals, quota, and latest events for tenant."""
    period_ym = _current_period_ym()
    limit = get_tenant_ai_limit(db, tenant_id=tenant_id)
    events = list(
        db.scalars(
            select(UsageEvent)
            .where(UsageEvent.tenant_id == tenant_id, UsageEvent.period_ym == period_ym)
            .order_by(UsageEvent.created_at.desc())
            .limit(100)
        ).all()
    )
    # Total every event in the period: the event list above is only the latest 100.
    used = int(
        db.scalar(
            select(func.coalesce(func.sum(UsageEvent.amount), 0)).where(
                UsageEvent.tenant_id == tenant_id,
                UsageEvent.period_ym == period_ym,
            )
        )
        or 0
    )
    remaining = max(0, limit - used)
    telemetry_registry.set_tenant_ai_quota(
        tenant_pseudonym=pseudonymize_tenant_id(tenant_id),
        used=used,
        limit=limit,
    )
    return UsageSummaryOut(
        period_ym=period_ym,
        monthly_ai_limit=limit,
        used_this_period=used,
        remaining_this_period=remaining,
        quota_exceeded=used >= limit,
        events=[
            UsageEventOut(
                id=e.id,
                source_event_id=e.source_event_id,
                metric=e.metric,
                amount=e.amount,
                period_ym=e.period_ym,
                created_at=e.created_at,
            )
            for e in events
        ],
    )


def update_tenant_quota(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    monthly_ai_limit: int,
    correlation_id: str | None = None,
) -> UsageSummaryOut:
    """Set configurable monthly AI cap for active tenant."""
    quota = db.scalar(select(TenantQuota).where(TenantQuota.tenant_id == tenant_id))
    previous_limit = quota.monthly_ai_limit if quota is not None else DEFAULT_MONTHLY_AI_LIMIT
    now = datetime.now(tz=UTC)
    if quota is None:
        quota = TenantQuota(
            tenant_id=tenant_id,
            monthly_ai_limit=monthly_ai_limit,
            updated_at=now,
            version=1,
        )
        db.add(quota)
    else:
        quota.monthly_ai_limit = monthly_ai_limit
        quota.updated_at = now
        quota.version += 1

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_kind="user",
        actor_id=str(actor_user_id),
        action="usage.quota_updated",
        resource_type="tenant_quota",
        resource_id=str(tenant_id),
        policy_result="allowed",
        delta={"monthly_ai_limit": monthly_ai_limit, "previous_limit": previous_limit},
        correlation_id=correlation_id,
    )
    db.commit()
    return get_usage_summary(db, tenant_id=tenant_id)


def compute_dashboard_metrics(db: Session, *, tenant_id: uuid.UUID) -> DashboardMetricsOut:
    """Compute factual, tenant-scoped analytics via SQL aggregates and column projections."""
    emails_total = int(
        db.scalar(
            select(func.count()).select_from(Email).where(Email.tenant_id == tenant_id)
        )
        or 0
    )

    inquiries_by_status: dict[str, int] = {
        str(st): int(cnt)
        for st, cnt in db.execute(
            select(Inquiry.status, func.count())
            .where(Inquiry.tenant_id == tenant_id)
            .group_by(Inquiry.status)
        ).all()
    }
    inquiry_created_map: dict[uuid.UUID, datetime] = {
        inq_id: _as_utc(created_at)
        for inq_id, created_at in db.execute(
            select(Inquiry.id, Inquiry.created_at).where(Inquiry.tenant_id == tenant_id)
        ).all()
    }

    quotes_by_status: dict[str, int] = {
        str(st): int(cnt)
        for st, cnt in db.execute(
            select(Quote.status, func.count())
            .where(Quote.tenant_id == tenant_id)
            .group_by(Quote.status)
        ).all()
    }
    durations: list[float] = []
    for inq_id, q_created_at in db.execute(
        select(Quote.inquiry_id, Quote.created_at).where(Quote.tenant_id == tenant_id)
    ).all():
        if inq_id in inquiry_created_map:
            delta_s = (_as_utc(q_created_at) - inquiry_created_map[inq_id]).total_seconds()
            if delta_s >= 0:
                durations.append(delta_s)

    avg_handling = round(sum(durations) / len(durations), 2) if durations else None

    shipments_by_status: dict[str, int] = {
        str(st): int(cnt)
        for st, cnt in db.execute(
            select(Shipment.status, func.count())
            .where(Shipment.tenant_id == tenant_id)
            .group_by(Shipment.status)
        ).all()
    }

    open_exceptions = int(
        db.scalar(
            select(func.count())
            .select_from(ExceptionRecord)
            .where(
                ExceptionRecord.tenant_id == tenant_id,
                ExceptionRecord.state.in_(["open", "reopened"]),
            )
        )
        or 0
    )

    period_ym = _current_period_ym()
    usage_total = int(
        db.scalar(
            select(func.coalesce(func.sum(UsageEvent.amount), 0)).where(
                UsageEvent.tenant_id == tenant_id,
                UsageEvent.period_ym == period_ym,
            )
        )
        or 0
    )

    return DashboardMetricsOut(
        emails_total=emails_total,
        inquiries_by_status=inquiries_by_status,
        quotes_by_status=quotes_by_status,
        shipments_by_status=shipments_by_status,
        open_exceptions=open_exceptions,
        avg_inquiry_to_quote_seconds=avg_handling,
        usage_period_ym=period_ym,
        usage_period_total=usage_total,
    )
