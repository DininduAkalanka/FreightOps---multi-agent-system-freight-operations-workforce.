"""Tenant-isolated services for pricing rules, rate CSV import, and distinct publishing."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import status
from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.dependencies import TenantContext
from app.core.config import Settings
from app.core.database import lock_until_transaction_ends
from app.core.errors import AppProblemError
from app.core.pagination import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    CursorPage,
    decode_cursor,
    encode_cursor,
)
from app.rates.importer import parse_and_validate_rate_csv
from app.rates.models import PricingRule, RateRow, RateVersion
from app.rates.rule_config import USABLE_RULE_KINDS, check_rule_config
from app.rates.schemas import (
    PricingRuleCreateIn,
    PricingRuleOut,
    RateCsvImportIn,
    RateRowOut,
    RateVersionOut,
    RateVersionPublishIn,
    RateVersionSummaryOut,
)


def _fmt_dec(value: Decimal) -> str:
    normalized = value.normalize()
    _, _, exponent = normalized.as_tuple()
    if isinstance(exponent, int) and exponent > 0:
        normalized = normalized.quantize(Decimal(1))
    return format(normalized, "f")


def independently_approved() -> ColumnElement[bool]:
    """Rules usable for pricing: approved by a person other than their creator.

    Rules approved by their own creator, before this was enforced, do not qualify.
    """
    return and_(
        PricingRule.status == "approved",
        PricingRule.approved_by_user_id.is_not(None),
        PricingRule.approved_by_user_id != PricingRule.created_by_user_id,
    )


def _rule_status(rule: PricingRule) -> str:
    """Same test as independently_approved, for one row: self-approved counts as draft."""
    if rule.status == "approved" and rule.approved_by_user_id in (None, rule.created_by_user_id):
        return "draft"
    return rule.status


def _rule_out(rule: PricingRule) -> PricingRuleOut:
    return PricingRuleOut(
        id=rule.id,
        rule_ref=rule.rule_ref,
        rule_version=rule.rule_version,
        rule_kind=rule.rule_kind,
        status=_rule_status(rule),
        config_json=dict(rule.config_json),
        created_by_user_id=rule.created_by_user_id,
        approved_by_user_id=rule.approved_by_user_id,
        created_at=rule.created_at,
    )


def _refuse_reference_of_another_kind(
    rule_ref: str, rule_kind: str, versions: Iterable[PricingRule]
) -> None:
    """A reference in use keeps its kind: rates name it as a surcharge or a volumetric rule."""
    for other in versions:
        if (
            other.rule_kind != rule_kind
            and other.rule_kind in USABLE_RULE_KINDS
            and _rule_status(other) == "approved"
        ):
            raise AppProblemError(
                status_code=status.HTTP_409_CONFLICT,
                code="PRICING_RULE_KIND_CONFLICT",
                title="Reference already used by another kind of rule",
                detail=(
                    f"{rule_ref} is in use as a {other.rule_kind} rule. "
                    "Save this rule with a different reference."
                ),
            )


def create_pricing_rule(
    db: Session,
    *,
    ctx: TenantContext,
    payload: PricingRuleCreateIn,
    correlation_id: str | None = None,
) -> PricingRuleOut:
    """Register a draft pricing rule; it has no effect until someone else approves it."""
    # One at a time per reference, so copies sent together get the clear answer below.
    lock_until_transaction_ends(db, "pricing-rule", str(ctx.tenant_id), payload.rule_ref)
    versions = list(
        db.scalars(
            select(PricingRule).where(
                PricingRule.tenant_id == ctx.tenant_id,
                PricingRule.rule_ref == payload.rule_ref,
            )
        ).all()
    )
    if any(v.rule_version == payload.rule_version for v in versions):
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="PRICING_RULE_EXISTS",
            title="Pricing rule already exists",
            detail=f"Rule {payload.rule_ref} v{payload.rule_version} is already registered.",
        )
    _refuse_reference_of_another_kind(payload.rule_ref, payload.rule_kind, versions)

    rule = PricingRule(
        tenant_id=ctx.tenant_id,
        rule_ref=payload.rule_ref,
        rule_version=payload.rule_version,
        rule_kind=payload.rule_kind,
        status="draft",
        config_json=dict(payload.config_json),
        created_by_user_id=ctx.user.id,
        approved_by_user_id=None,
    )
    db.add(rule)
    db.flush()
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="pricing_rule.created",
        resource_type="pricing_rule",
        resource_id=str(rule.id),
        policy_result="allowed",
        delta={"rule_ref": rule.rule_ref, "rule_kind": rule.rule_kind},
        correlation_id=correlation_id,
    )
    db.commit()
    return _rule_out(rule)


def approve_pricing_rule(
    db: Session,
    *,
    ctx: TenantContext,
    rule_id: uuid.UUID,
    correlation_id: str | None = None,
) -> PricingRuleOut:
    """Approve a draft rule as someone other than its creator; replaces the version in use."""
    rule_ref = db.scalar(
        select(PricingRule.rule_ref).where(
            PricingRule.tenant_id == ctx.tenant_id, PricingRule.id == rule_id
        )
    )
    if rule_ref is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="PRICING_RULE_NOT_FOUND",
            title="Pricing rule not found",
            detail="No pricing rule exists in the active tenant with that identifier.",
        )
    # Lock every version in a fixed order, so two approvals cannot both end up in use.
    versions = list(
        db.scalars(
            select(PricingRule)
            .where(PricingRule.tenant_id == ctx.tenant_id, PricingRule.rule_ref == rule_ref)
            .order_by(PricingRule.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
    )
    rule = next(v for v in versions if v.id == rule_id)

    if rule.created_by_user_id == ctx.user.id:
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="user",
            actor_id=str(ctx.user.id),
            action="pricing_rule.approve_denied",
            resource_type="pricing_rule",
            resource_id=str(rule.id),
            policy_result="denied",
            delta={"reason": "self_approval_forbidden"},
            correlation_id=correlation_id,
        )
        db.commit()
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="SELF_APPROVAL_FORBIDDEN",
            title="Self-approval is forbidden",
            detail="A pricing rule must be approved by someone other than its creator.",
        )
    if _rule_status(rule) != "draft":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="PRICING_RULE_NOT_DRAFT",
            title="Pricing rule is not a draft",
            detail=f"This pricing rule is already {rule.status}.",
        )
    try:
        # Rules saved before settings were checked are checked here instead.
        check_rule_config(rule.rule_kind, dict(rule.config_json))
    except ValueError as exc:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="PRICING_RULE_INVALID",
            title="Pricing rule settings are not valid",
            detail=str(exc),
        ) from exc
    _refuse_reference_of_another_kind(rule.rule_ref, rule.rule_kind, versions)

    replaced = [v for v in versions if v.id != rule.id and v.status == "approved"]
    for version in replaced:
        version.status = "superseded"
    rule.status = "approved"
    rule.approved_by_user_id = ctx.user.id
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="pricing_rule.approved",
        resource_type="pricing_rule",
        resource_id=str(rule.id),
        policy_result="allowed",
        delta={
            "rule_ref": rule.rule_ref,
            "rule_version": rule.rule_version,
            "replaced_versions": [v.rule_version for v in replaced],
        },
        correlation_id=correlation_id,
    )
    db.commit()
    return _rule_out(rule)


def list_pricing_rules(db: Session, *, tenant_id: uuid.UUID) -> list[PricingRuleOut]:
    """List tenant-scoped pricing rules."""
    rows = list(
        db.scalars(
            select(PricingRule)
            .where(PricingRule.tenant_id == tenant_id)
            .order_by(PricingRule.rule_ref.asc(), PricingRule.created_at.desc())
        ).all()
    )
    return [_rule_out(r) for r in rows]


def import_rate_csv(
    db: Session,
    *,
    ctx: TenantContext,
    payload: RateCsvImportIn,
    correlation_id: str | None = None,
) -> RateVersionOut:
    """Validate rate CSV atomically into a draft RateVersion (FR-11, TC-11)."""
    # Newest last, as in pricing, so both use the same rule where older data has several.
    known_refs = {
        rule.rule_ref: rule.rule_kind
        for rule in db.scalars(
            select(PricingRule)
            .where(PricingRule.tenant_id == ctx.tenant_id, independently_approved())
            .order_by(PricingRule.created_at, PricingRule.id)
        )
    }
    parsed = parse_and_validate_rate_csv(payload.csv_content, known_rule_refs=known_refs)
    if parsed.errors:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="RATE_IMPORT_INVALID",
            title="Rate CSV validation failed",
            detail="One or more CSV rows violated rate import safety or validation rules.",
            errors=parsed.errors,
        )

    rate_version = RateVersion(
        tenant_id=ctx.tenant_id,
        name=payload.name,
        source_object_id=payload.source_object_id,
        status="draft",
        content_hash=parsed.content_hash,
        mapping_version=payload.mapping_version,
        created_by_user_id=ctx.user.id,
        version=1,
    )
    db.add(rate_version)
    db.flush()

    for row in parsed.rows:
        db.add(
            RateRow(
                tenant_id=ctx.tenant_id,
                rate_version_id=rate_version.id,
                rate_ref=row.rate_ref,
                carrier_ref=row.carrier_ref,
                mode=row.mode,
                origin_namespace=row.origin_namespace,
                origin_code=row.origin_code,
                destination_namespace=row.destination_namespace,
                destination_code=row.destination_code,
                service=row.service,
                basis=row.basis,
                min_qty=row.min_qty,
                max_qty=row.max_qty,
                currency=row.currency,
                unit_amount=row.unit_amount,
                minimum_charge=row.minimum_charge,
                effective_from=row.effective_from,
                effective_to=row.effective_to,
                priority=row.priority,
                surcharge_rule_ref=row.surcharge_rule_ref,
                volumetric_divisor_ref=row.volumetric_divisor_ref,
            )
        )

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="rate_version.imported",
        resource_type="rate_version",
        resource_id=str(rate_version.id),
        policy_result="allowed",
        delta={
            "name": rate_version.name,
            "row_count": len(parsed.rows),
            "content_hash": rate_version.content_hash,
        },
        correlation_id=correlation_id,
    )
    db.commit()
    return get_rate_version_detail(db, tenant_id=ctx.tenant_id, rate_version_id=rate_version.id)


def get_rate_version_detail(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    rate_version_id: uuid.UUID,
) -> RateVersionOut:
    """Load full RateVersion and ordered RateRow entries for the active tenant."""
    rv = db.scalar(
        select(RateVersion).where(
            RateVersion.tenant_id == tenant_id, RateVersion.id == rate_version_id
        )
    )
    if rv is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="RATE_VERSION_NOT_FOUND",
            title="Rate version not found",
            detail="No rate version exists in the active tenant with that identifier.",
        )

    rows = list(
        db.scalars(
            select(RateRow)
            .where(RateRow.tenant_id == tenant_id, RateRow.rate_version_id == rv.id)
            .order_by(RateRow.priority.asc(), RateRow.rate_ref.asc())
        ).all()
    )
    return RateVersionOut(
        id=rv.id,
        name=rv.name,
        status=rv.status,
        content_hash=rv.content_hash,
        mapping_version=rv.mapping_version,
        source_object_id=rv.source_object_id,
        created_by_user_id=rv.created_by_user_id,
        approved_by_user_id=rv.approved_by_user_id,
        approved_at=rv.approved_at,
        created_at=rv.created_at,
        updated_at=rv.updated_at,
        version=rv.version,
        rows=[
            RateRowOut(
                id=r.id,
                rate_ref=r.rate_ref,
                carrier_ref=r.carrier_ref,
                mode=r.mode,
                origin_namespace=r.origin_namespace,
                origin_code=r.origin_code,
                destination_namespace=r.destination_namespace,
                destination_code=r.destination_code,
                service=r.service,
                basis=r.basis,
                min_qty=_fmt_dec(r.min_qty),
                max_qty=_fmt_dec(r.max_qty),
                currency=r.currency,
                unit_amount=_fmt_dec(r.unit_amount),
                minimum_charge=_fmt_dec(r.minimum_charge),
                effective_from=r.effective_from,
                effective_to=r.effective_to,
                priority=r.priority,
                surcharge_rule_ref=r.surcharge_rule_ref,
                volumetric_divisor_ref=r.volumetric_divisor_ref,
            )
            for r in rows
        ],
    )


def list_rate_versions(
    db: Session,
    *,
    ctx: TenantContext,
    settings: Settings,
    status_filter: str | None = None,
    cursor: str | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
) -> CursorPage[RateVersionSummaryOut]:
    """Cursor-paginated rate version listing."""
    page_size = max(1, min(limit, MAX_PAGE_LIMIT))
    route = "rates:list"
    filter_fp = status_filter or ""

    stmt = select(RateVersion).where(RateVersion.tenant_id == ctx.tenant_id)
    if status_filter:
        stmt = stmt.where(RateVersion.status == status_filter)

    if cursor:
        last_dt, last_id = decode_cursor(
            cursor,
            secret=settings.secret_key.get_secret_value(),
            expected_tenant_id=ctx.tenant_id,
            expected_route=route,
            expected_filter_fingerprint=filter_fp,
        )
        stmt = stmt.where(
            or_(
                RateVersion.created_at < last_dt,
                and_(RateVersion.created_at == last_dt, RateVersion.id < last_id),
            )
        )

    stmt = stmt.order_by(RateVersion.created_at.desc(), RateVersion.id.desc()).limit(page_size + 1)
    rows = list(db.scalars(stmt).all())
    has_more = len(rows) > page_size
    items = rows[:page_size]

    next_cursor: str | None = None
    if has_more and items:
        tail = items[-1]
        next_cursor = encode_cursor(
            secret=settings.secret_key.get_secret_value(),
            tenant_id=ctx.tenant_id,
            route=route,
            created_at=tail.created_at,
            item_id=tail.id,
            filter_fingerprint=filter_fp,
        )

    rv_ids = [r.id for r in items]
    counts: dict[uuid.UUID, int] = {}
    if rv_ids:
        count_rows = db.execute(
            select(RateRow.rate_version_id, func.count())
            .where(RateRow.tenant_id == ctx.tenant_id, RateRow.rate_version_id.in_(rv_ids))
            .group_by(RateRow.rate_version_id)
        ).all()
        counts = {rv_id: int(cnt) for rv_id, cnt in count_rows}

    return CursorPage(
        items=[
            RateVersionSummaryOut(
                id=rv.id,
                name=rv.name,
                status=rv.status,
                content_hash=rv.content_hash,
                mapping_version=rv.mapping_version,
                row_count=counts.get(rv.id, 0),
                created_by_user_id=rv.created_by_user_id,
                approved_by_user_id=rv.approved_by_user_id,
                approved_at=rv.approved_at,
                created_at=rv.created_at,
                version=rv.version,
            )
            for rv in items
        ],
        next_cursor=next_cursor,
        has_more=has_more,
    )


def publish_rate_version(
    db: Session,
    *,
    ctx: TenantContext,
    rate_version_id: uuid.UUID,
    payload: RateVersionPublishIn,
    correlation_id: str | None = None,
) -> RateVersionOut:
    """Publish a draft rate version; strictly requires a reviewer distinct from creator."""
    rv = db.scalar(
        select(RateVersion)
        .where(RateVersion.tenant_id == ctx.tenant_id, RateVersion.id == rate_version_id)
        .with_for_update()
    )
    if rv is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="RATE_VERSION_NOT_FOUND",
            title="Rate version not found",
            detail="No rate version exists in the active tenant with that identifier.",
        )

    if rv.created_by_user_id == ctx.user.id:
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="user",
            actor_id=str(ctx.user.id),
            action="rate_version.publish_denied",
            resource_type="rate_version",
            resource_id=str(rv.id),
            policy_result="denied",
            delta={"reason": "self_approval_forbidden"},
            correlation_id=correlation_id,
        )
        db.commit()
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="SELF_APPROVAL_FORBIDDEN",
            title="Self-approval is forbidden",
            detail="A rate version must be published by an authorized reviewer other than creator.",
        )

    if rv.version != payload.expected_version:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="RATE_VERSION_CONFLICT",
            title="Stale rate version",
            detail=f"Expected version {payload.expected_version}, current version is {rv.version}.",
        )
    if rv.status != "draft":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="RATE_VERSION_NOT_DRAFT",
            title="Rate version is immutable",
            detail=f"Cannot publish rate version in state '{rv.status}'.",
        )

    now = datetime.now(tz=UTC)
    rv.status = "published"
    rv.approved_by_user_id = ctx.user.id
    rv.approved_at = now
    rv.version += 1
    rv.updated_at = now

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="rate_version.published",
        resource_type="rate_version",
        resource_id=str(rv.id),
        policy_result="allowed",
        delta={"content_hash": rv.content_hash, "version": rv.version},
        correlation_id=correlation_id,
    )
    db.commit()
    return get_rate_version_detail(db, tenant_id=ctx.tenant_id, rate_version_id=rv.id)
