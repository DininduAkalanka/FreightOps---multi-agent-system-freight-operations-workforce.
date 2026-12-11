"""Pure deterministic Decimal freight pricing engine (FR-12, FR-13, BR-04, BR-05, TC-13).

Zero floating-point arithmetic and zero LLM-generated numbers are used here.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from app.core.errors import FieldErrorDetail
from app.inquiries.models import InquiryRevision
from app.rates.importer import CURRENCY_QUANTIZE, SUPPORTED_CURRENCIES
from app.rates.models import PricingRule, RateRow, RateVersion

_WEIGHT_TO_KG_FACTOR: dict[str, Decimal] = {
    "kg": Decimal("1"),
    "mt": Decimal("1000"),
    "lbs": Decimal("0.45359237"),
}


class PricingBlockedError(Exception):
    """Raised when firm quote computation is blocked by missing inputs, rate, FX, or rules."""

    def __init__(
        self,
        *,
        code: str,
        title: str,
        detail: str,
        errors: list[FieldErrorDetail] | None = None,
    ) -> None:
        super().__init__(detail)
        self.code = code
        self.title = title
        self.detail = detail
        self.errors = errors or []


@dataclass(frozen=True, slots=True)
class ComputedQuoteLine:
    """Single deterministic quantized charge breakdown item."""

    line_order: int
    charge_code: str
    description: str
    basis: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal
    currency: str
    source_rate_row_id: uuid.UUID | None


@dataclass(frozen=True, slots=True)
class PricingCalculationResult:
    """Full deterministic quotation output bound to immutable payload hash."""

    currency: str
    subtotal: Decimal
    total: Decimal
    expires_at: datetime
    rule_version: str
    input_snapshot: dict[str, Any]
    lines: list[ComputedQuoteLine]
    payload_hash: str
    draft_text: str


def quantize_money(amount: Decimal, currency: str) -> Decimal:
    """Round monetary amount using currency minor unit and ROUND_HALF_UP."""
    unit = CURRENCY_QUANTIZE.get(currency.upper())
    if unit is None:
        raise PricingBlockedError(
            code="UNSUPPORTED_CURRENCY",
            title="Unsupported currency",
            detail=f"Currency '{currency}' is not configured for rounding.",
            errors=[FieldErrorDetail(field="currency", reason="unsupported")],
        )
    return amount.quantize(unit, rounding=ROUND_HALF_UP)


def format_money(amount: Decimal, currency: str) -> str:
    """Render quantized Decimal string fixed to currency minor units."""
    return format(quantize_money(amount, currency), "f")


def _resolve_fx_multiplier(
    *,
    source_currency: str,
    target_currency: str,
    effective_date: date,
    fx_rule: PricingRule | None,
) -> Decimal:
    src = source_currency.upper()
    tgt = target_currency.upper()
    if src == tgt:
        return Decimal("1")
    if fx_rule is None or fx_rule.status != "approved" or fx_rule.rule_kind != "fx":
        raise PricingBlockedError(
            code="CURRENCY_MISMATCH",
            title="Currency conversion requires approved FX rule",
            detail=f"Rate currency {src} differs from quote currency {tgt} without approved FX.",
            errors=[FieldErrorDetail(field="currency", reason=f"missing_fx:{src}->{tgt}")],
        )

    cfg = fx_rule.config_json or {}
    expires_str = cfg.get("expires_on")
    if expires_str:
        try:
            exp_date = date.fromisoformat(str(expires_str))
        except ValueError as exc:
            raise PricingBlockedError(
                code="FX_RULE_INVALID",
                title="Invalid FX expiry date",
                detail="Approved FX rule has invalid expires_on format.",
            ) from exc
        if effective_date > exp_date:
            raise PricingBlockedError(
                code="FX_EXPIRED",
                title="Approved FX snapshot expired",
                detail=f"FX rule {fx_rule.rule_ref} expired on {exp_date.isoformat()}.",
                errors=[FieldErrorDetail(field="fx_rule_ref", reason="expired")],
            )

    pairs = cfg.get("pairs", {})
    pair_key = f"{src}->{tgt}"
    if not isinstance(pairs, dict) or pair_key not in pairs:
        raise PricingBlockedError(
            code="CURRENCY_MISMATCH",
            title="Missing FX currency pair",
            detail=f"FX rule {fx_rule.rule_ref} does not contain pair {pair_key}.",
            errors=[FieldErrorDetail(field="currency", reason=f"missing_pair:{pair_key}")],
        )
    try:
        rate = Decimal(str(pairs[pair_key]))
        if rate <= 0 or not rate.is_finite():
            raise InvalidOperation
    except (InvalidOperation, ValueError) as exc:
        raise PricingBlockedError(
            code="FX_RULE_INVALID",
            title="Invalid FX multiplier",
            detail=f"Invalid FX rate for {pair_key}.",
        ) from exc
    return rate


def calculate_deterministic_quote(
    *,
    inquiry_id: uuid.UUID,
    inquiry_rev: InquiryRevision,
    rate_version: RateVersion,
    rate_rows: list[RateRow],
    rules_by_ref: dict[str, PricingRule],
    service: str,
    target_currency: str,
    explicit_rate_row_id: uuid.UUID | None = None,
    fx_rule_ref: str | None = None,
    valid_days: int = 14,
    reference_now: datetime | None = None,
) -> PricingCalculationResult:
    """Compute a deterministic Decimal quotation from confirmed inputs and approved rates."""
    now = reference_now or datetime.now(tz=UTC)
    tgt_ccy = target_currency.upper()
    if tgt_ccy not in SUPPORTED_CURRENCIES:
        raise PricingBlockedError(
            code="UNSUPPORTED_CURRENCY",
            title="Unsupported target currency",
            detail=f"Currency '{tgt_ccy}' is not supported.",
            errors=[FieldErrorDetail(field="currency", reason="unsupported")],
        )

    if rate_version.status != "published":
        raise PricingBlockedError(
            code="RATE_VERSION_NOT_PUBLISHED",
            title="Unapproved rate version",
            detail="Only reviewer-published RateVersions may be used for firm quotation.",
            errors=[FieldErrorDetail(field="rate_version_id", reason="not_published")],
        )

    # Validate confirmed inquiry mandatory lane and cargo specs
    missing: list[FieldErrorDetail] = []
    if not inquiry_rev.mode:
        missing.append(FieldErrorDetail(field="mode", reason="missing"))
    if not inquiry_rev.origin_code or not inquiry_rev.origin_namespace:
        missing.append(FieldErrorDetail(field="origin", reason="missing"))
    if not inquiry_rev.destination_code or not inquiry_rev.destination_namespace:
        missing.append(FieldErrorDetail(field="destination", reason="missing"))
    if inquiry_rev.gross_weight is None or not inquiry_rev.weight_unit:
        missing.append(FieldErrorDetail(field="gross_weight", reason="missing"))
    if missing:
        raise PricingBlockedError(
            code="MISSING_CRITICAL_FIELDS",
            title="Missing required confirmed inquiry fields",
            detail="Firm quote blocked until mode, origin, destination, and gross_weight exist.",
            errors=missing,
        )

    weight_unit = (inquiry_rev.weight_unit or "").lower()
    if weight_unit not in _WEIGHT_TO_KG_FACTOR:
        raise PricingBlockedError(
            code="UNSUPPORTED_UNIT",
            title="Unsupported weight unit",
            detail=(
                f"Weight unit '{inquiry_rev.weight_unit}' cannot be normalized deterministically."
            ),
            errors=[FieldErrorDetail(field="weight_unit", reason="unsupported")],
        )
    raw_gross = Decimal(str(inquiry_rev.gross_weight)) * _WEIGHT_TO_KG_FACTOR[weight_unit]
    gross_kg = raw_gross.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

    eff_date = inquiry_rev.readiness_date or now.date()
    svc_upper = service.upper()

    # Step 1: Match lane, mode, namespace, service
    lane_rows = [
        r
        for r in rate_rows
        if r.mode.lower() == str(inquiry_rev.mode).lower()
        and r.origin_namespace == inquiry_rev.origin_namespace
        and r.origin_code == inquiry_rev.origin_code
        and r.destination_namespace == inquiry_rev.destination_namespace
        and r.destination_code == inquiry_rev.destination_code
        and r.service.upper() == svc_upper
    ]
    if not lane_rows:
        raise PricingBlockedError(
            code="RATE_UNAVAILABLE",
            title="No matching carrier rate found",
            detail=(
                f"No approved rate rows in rate version for {inquiry_rev.mode} "
                f"{inquiry_rev.origin_code}->{inquiry_rev.destination_code} ({svc_upper})."
            ),
            errors=[FieldErrorDetail(field="rate_version_id", reason="no_lane_match")],
        )

    # Step 2: Filter by effective period
    active_rows = [r for r in lane_rows if r.effective_from <= eff_date <= r.effective_to]
    if not active_rows:
        raise PricingBlockedError(
            code="RATE_EXPIRED",
            title="Matching lane rates are expired or not yet effective",
            detail=f"No rate rows are active on effective date {eff_date.isoformat()}.",
            errors=[FieldErrorDetail(field="rate_version_id", reason="expired")],
        )

    # Step 3: Resolve chargeable quantity per candidate row's basis & volumetric rule
    eligible_candidates: list[tuple[RateRow, Decimal, dict[str, Any]]] = []
    vol_blocked_reason: str | None = None

    for row in active_rows:
        qty_info: dict[str, Any] = {"gross_kg": str(gross_kg)}
        if row.basis == "per_kg":
            chargeable_qty = gross_kg
            if row.volumetric_divisor_ref:
                vol_rule = rules_by_ref.get(row.volumetric_divisor_ref)
                if vol_rule is None or vol_rule.rule_kind != "volumetric":
                    raise PricingBlockedError(
                        code="MISSING_VOLUMETRIC_RULE",
                        title="Missing volumetric divisor rule",
                        detail=(
                            f"Referenced volumetric rule '{row.volumetric_divisor_ref}' missing."
                        ),
                        errors=[
                            FieldErrorDetail(
                                field="volumetric_divisor_ref", reason="rule_not_found"
                            )
                        ],
                    )
                require_vol = bool(vol_rule.config_json.get("require_volume", True))
                if inquiry_rev.volume is None or (inquiry_rev.volume_unit or "").lower() != "cbm":
                    if require_vol:
                        vol_blocked_reason = (
                            "Volume (cbm) required for volumetric weight divisor calculation."
                        )
                        continue
                else:
                    divisor = Decimal(str(vol_rule.config_json["divisor_cm3_per_kg"]))
                    vol_cbm = Decimal(str(inquiry_rev.volume))
                    volumetric_kg = ((vol_cbm * Decimal("1000000")) / divisor).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                    chargeable_qty = max(gross_kg, volumetric_kg)
                    qty_info.update(
                        {
                            "volume_cbm": str(vol_cbm),
                            "volumetric_divisor_cm3_per_kg": str(divisor),
                            "volumetric_kg": str(volumetric_kg),
                        }
                    )
            qty_info["chargeable_qty"] = str(chargeable_qty)
            qty_info["chargeable_unit"] = "kg"
        elif row.basis == "per_cbm":
            if inquiry_rev.volume is None or (inquiry_rev.volume_unit or "").lower() != "cbm":
                vol_blocked_reason = "Volume (cbm) is required for per_cbm rate tier."
                continue
            chargeable_qty = Decimal(str(inquiry_rev.volume))
            qty_info["chargeable_qty"] = str(chargeable_qty)
            qty_info["chargeable_unit"] = "cbm"
        elif row.basis == "flat":
            chargeable_qty = Decimal("1")
            qty_info["chargeable_qty"] = "1"
            qty_info["chargeable_unit"] = "shipment"
        elif row.basis == "per_container":
            if inquiry_rev.package_count is None:
                vol_blocked_reason = "Package/container count required for per_container rate."
                continue
            chargeable_qty = Decimal(inquiry_rev.package_count)
            qty_info["chargeable_qty"] = str(chargeable_qty)
            qty_info["chargeable_unit"] = "container"
        else:
            raise PricingBlockedError(
                code="UNSUPPORTED_BASIS",
                title="Unsupported rate basis",
                detail=f"Rate basis '{row.basis}' is unsupported.",
            )

        if row.min_qty <= chargeable_qty <= row.max_qty:
            eligible_candidates.append((row, chargeable_qty, qty_info))

    if vol_blocked_reason and not eligible_candidates:
        raise PricingBlockedError(
            code="MISSING_VOLUME_FOR_VOLUMETRIC_RULE",
            title="Missing dimensions or volume for chargeable weight",
            detail=vol_blocked_reason,
            errors=[FieldErrorDetail(field="volume", reason="missing_for_chargeable_weight")],
        )

    if not eligible_candidates:
        raise PricingBlockedError(
            code="RATE_BAND_MISMATCH",
            title="No active rate band matches chargeable quantity",
            detail="No active rate row quantity band covers the shipment quantity.",
            errors=[FieldErrorDetail(field="rate_version_id", reason="quantity_out_of_band")],
        )

    # Step 4: Deterministic candidate selection (explicit ID or unambiguous top priority)
    if explicit_rate_row_id is not None:
        matched = [c for c in eligible_candidates if c[0].id == explicit_rate_row_id]
        if not matched:
            raise PricingBlockedError(
                code="SELECTED_RATE_ROW_INELIGIBLE",
                title="Requested rate row not eligible",
                detail="Selected rate_row_id does not match confirmed lane/date/quantity.",
                errors=[FieldErrorDetail(field="rate_row_id", reason="ineligible")],
            )
        selected_row, chargeable_qty, qty_snapshot = matched[0]
    else:
        min_prio = min(c[0].priority for c in eligible_candidates)
        top_candidates = [c for c in eligible_candidates if c[0].priority == min_prio]
        if len(top_candidates) > 1:
            raise PricingBlockedError(
                code="AMBIGUOUS_RATE_CANDIDATES",
                title="Multiple top-priority rate candidates match",
                detail=(
                    f"{len(top_candidates)} rate rows match at priority {min_prio}; "
                    "select rate_row_id explicitly."
                ),
                errors=[
                    FieldErrorDetail(field="rate_row_id", reason=f"candidate:{c[0].rate_ref}")
                    for c in top_candidates
                ],
            )
        selected_row, chargeable_qty, qty_snapshot = top_candidates[0]

    # Step 5: Compute base freight + surcharges + tax in Decimal
    fx_rule = rules_by_ref.get(fx_rule_ref) if fx_rule_ref else None
    # A currency rate that ended before today is stale, even for cargo that was ready earlier.
    fx_date = max(eff_date, now.date())
    fx_mult = _resolve_fx_multiplier(
        source_currency=selected_row.currency,
        target_currency=tgt_ccy,
        effective_date=fx_date,
        fx_rule=fx_rule,
    )
    unit_price_tgt = quantize_money(Decimal(str(selected_row.unit_amount)) * fx_mult, tgt_ccy)
    min_charge_tgt = quantize_money(Decimal(str(selected_row.minimum_charge)) * fx_mult, tgt_ccy)
    raw_freight = Decimal(str(chargeable_qty)) * Decimal(str(selected_row.unit_amount)) * fx_mult
    freight_amount = quantize_money(max(raw_freight, min_charge_tgt), tgt_ccy)

    desc_freight = (
        f"{selected_row.carrier_ref} {selected_row.mode.upper()} "
        f"Freight ({selected_row.rate_ref})"
    )
    lines: list[ComputedQuoteLine] = [
        ComputedQuoteLine(
            line_order=1,
            charge_code="FREIGHT",
            description=desc_freight[:200],
            basis=selected_row.basis,
            quantity=chargeable_qty,
            unit_price=unit_price_tgt,
            amount=freight_amount,
            currency=tgt_ccy,
            source_rate_row_id=selected_row.id,
        )
    ]

    rule_versions = [f"rate:{rate_version.content_hash[:12]}"]
    tax_rate = Decimal("0")
    fx_used = selected_row.currency.upper() != tgt_ccy

    if selected_row.surcharge_rule_ref:
        surcharge_rule = rules_by_ref.get(selected_row.surcharge_rule_ref)
        if surcharge_rule is None or surcharge_rule.rule_kind != "surcharge":
            raise PricingBlockedError(
                code="MISSING_SURCHARGE_RULE",
                title="Missing mandatory surcharge rule",
                detail=f"Surcharge rule '{selected_row.surcharge_rule_ref}' is missing.",
                errors=[FieldErrorDetail(field="surcharge_rule_ref", reason="missing")],
            )
        rule_versions.append(f"{surcharge_rule.rule_ref}:{surcharge_rule.rule_version}")
        cfg = surcharge_rule.config_json or {}
        tax_rate = Decimal(str(cfg.get("tax_rate", "0")))
        line_order = 2
        for item in cfg.get("lines", []):
            code = str(item["charge_code"])
            desc = str(item.get("description", code))
            calc_type = str(item.get("calc_type", "fixed"))
            item_ccy = str(item.get("currency", tgt_ccy)).upper()
            item_fx = _resolve_fx_multiplier(
                source_currency=item_ccy,
                target_currency=tgt_ccy,
                effective_date=fx_date,
                fx_rule=fx_rule,
            )
            fx_used = fx_used or item_ccy != tgt_ccy
            raw_unit = Decimal(str(item["amount"])) * item_fx
            if calc_type == "per_kg":
                line_qty = chargeable_qty
                line_amt = quantize_money(line_qty * raw_unit, tgt_ccy)
                basis_lbl = "per_kg"
            elif calc_type == "percent_of_freight":
                line_qty = freight_amount
                pct_val = Decimal(str(item["amount"]))
                line_amt = quantize_money((freight_amount * pct_val) / Decimal("100"), tgt_ccy)
                raw_unit = pct_val
                basis_lbl = "percent"
            else:
                line_qty = Decimal("1")
                line_amt = quantize_money(raw_unit, tgt_ccy)
                basis_lbl = "fixed"

            lines.append(
                ComputedQuoteLine(
                    line_order=line_order,
                    charge_code=code,
                    description=desc,
                    basis=basis_lbl,
                    quantity=line_qty,
                    unit_price=quantize_money(raw_unit, tgt_ccy),
                    amount=line_amt,
                    currency=tgt_ccy,
                    source_rate_row_id=selected_row.id,
                )
            )
            line_order += 1

    subtotal = quantize_money(sum((ln.amount for ln in lines), Decimal("0")), tgt_ccy)
    tax_amount = quantize_money(subtotal * tax_rate, tgt_ccy) if tax_rate > 0 else Decimal("0")
    if tax_amount > 0:
        lines.append(
            ComputedQuoteLine(
                line_order=len(lines) + 1,
                charge_code="TAX",
                description="Configured Tax",
                basis="percent",
                quantity=subtotal,
                unit_price=tax_rate,
                amount=tax_amount,
                currency=tgt_ccy,
                source_rate_row_id=None,
            )
        )
    total = quantize_money(subtotal + tax_amount, tgt_ccy)

    # Quote validity cannot exceed selected rate effective_to window
    max_valid_until = datetime.combine(
        selected_row.effective_to, datetime.max.time(), tzinfo=UTC
    )
    requested_expires = now + timedelta(days=valid_days)
    expires_at = min(requested_expires, max_valid_until)
    fx_snapshot: dict[str, str] = {}
    if fx_used and fx_rule is not None:
        rule_versions.append(f"{fx_rule.rule_ref}:{fx_rule.rule_version}")
        fx_snapshot = {
            "fx_rule_ref": fx_rule.rule_ref,
            "fx_rule_version": fx_rule.rule_version,
        }
        fx_ends = fx_rule.config_json.get("expires_on")
        if fx_ends:
            # Nor can a quote outlive the currency rate it was priced with.
            fx_last_moment = datetime.combine(
                date.fromisoformat(str(fx_ends)), datetime.max.time(), tzinfo=UTC
            )
            expires_at = min(expires_at, fx_last_moment)
    rule_ver_str = "|".join(rule_versions)

    input_snapshot: dict[str, Any] = {
        "inquiry_revision": inquiry_rev.revision,
        "mode": inquiry_rev.mode,
        "origin": f"{inquiry_rev.origin_namespace}:{inquiry_rev.origin_code}",
        "destination": f"{inquiry_rev.destination_namespace}:{inquiry_rev.destination_code}",
        "service": svc_upper,
        "effective_date": eff_date.isoformat(),
        "rate_row_ref": selected_row.rate_ref,
        "rate_row_id": str(selected_row.id),
        "tax_rate": str(tax_rate),
        "fx_multiplier": str(fx_mult),
        **fx_snapshot,
        **qty_snapshot,
    }

    hash_payload = json.dumps(
        {
            "inquiry_id": str(inquiry_id),
            "inquiry_revision": inquiry_rev.revision,
            "rate_version_id": str(rate_version.id),
            "rule_version": rule_ver_str,
            "currency": tgt_ccy,
            "subtotal": format_money(subtotal, tgt_ccy),
            "total": format_money(total, tgt_ccy),
            "expires_at": expires_at.isoformat(),
            "lines": [
                {
                    "order": ln.line_order,
                    "code": ln.charge_code,
                    "basis": ln.basis,
                    "qty": str(ln.quantity),
                    "unit_price": format_money(ln.unit_price, tgt_ccy),
                    "amount": format_money(ln.amount, tgt_ccy),
                }
                for ln in lines
            ],
        },
        sort_keys=True,
    )
    payload_hash = hashlib.sha256(hash_payload.encode("utf-8")).hexdigest()

    line_summary = "\n".join(
        f"- {ln.charge_code} ({ln.description}): {format_money(ln.amount, tgt_ccy)} {tgt_ccy}"
        for ln in lines
    )
    mode_lbl = str(inquiry_rev.mode or "UNKNOWN").upper()
    draft_text = (
        f"Draft Quotation | {mode_lbl} {inquiry_rev.origin_code} -> "
        f"{inquiry_rev.destination_code} ({svc_upper})\n"
        f"Chargeable basis: {qty_snapshot.get('chargeable_qty')} "
        f"{qty_snapshot.get('chargeable_unit')}\n"
        f"{line_summary}\n"
        f"Total: {format_money(total, tgt_ccy)} {tgt_ccy}\n"
        f"Valid until (UTC): {expires_at.date().isoformat()}\n"
        "Notice: Draft quotation pending human approval; not an outbound offer or booking."
    )

    return PricingCalculationResult(
        currency=tgt_ccy,
        subtotal=subtotal,
        total=total,
        expires_at=expires_at,
        rule_version=rule_ver_str[:64],
        input_snapshot=input_snapshot,
        lines=lines,
        payload_hash=payload_hash,
        draft_text=draft_text,
    )
