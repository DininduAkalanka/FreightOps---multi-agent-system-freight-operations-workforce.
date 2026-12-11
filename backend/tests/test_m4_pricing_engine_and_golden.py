"""TC-12 & TC-13 tests: deterministic Decimal pricing, golden 1300.00 USD, rounding, FX."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from app.inquiries.models import InquiryRevision
from app.quotations.pricing import (
    PricingBlockedError,
    PricingCalculationResult,
    calculate_deterministic_quote,
    format_money,
    quantize_money,
)
from app.rates.models import PricingRule, RateRow, RateVersion


def _make_golden_fixtures(
    *,
    gross_weight: Decimal = Decimal("350"),
    volume: Decimal | None = Decimal("1.5"),
    readiness_date: date = date(2026, 6, 15),
    rate_status: str = "published",
    rate_currency: str = "USD",
    unit_amount: Decimal = Decimal("3.00"),
    minimum_charge: Decimal = Decimal("100.00"),
    eff_to: date = date(2026, 12, 31),
) -> tuple[uuid.UUID, InquiryRevision, RateVersion, list[RateRow], dict[str, PricingRule]]:
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    inquiry_id = uuid.uuid4()
    rv_id = uuid.uuid4()
    row_id = uuid.uuid4()

    inq_rev = InquiryRevision(
        tenant_id=tenant_id,
        id=uuid.uuid4(),
        inquiry_id=inquiry_id,
        revision=1,
        source_kind="human_corrected",
        mode="air",
        origin_namespace="IATA",
        origin_code="FRA",
        destination_namespace="IATA",
        destination_code="ORD",
        gross_weight=gross_weight,
        weight_unit="kg",
        volume=volume,
        volume_unit="cbm" if volume is not None else None,
        readiness_date=readiness_date,
        created_by_user_id=user_id,
        confirmed_by_user_id=user_id,
        confirmed_at=datetime(2026, 6, 1, tzinfo=UTC),
    )

    rv = RateVersion(
        tenant_id=tenant_id,
        id=rv_id,
        name="Golden Synthetic Air",
        status=rate_status,
        content_hash="f" * 64,
        mapping_version="csv-v1",
        created_by_user_id=user_id,
    )

    row = RateRow(
        tenant_id=tenant_id,
        id=row_id,
        rate_version_id=rv_id,
        rate_ref="AIR-GOLDEN-01",
        carrier_ref="CARR-SYNTH",
        mode="air",
        origin_namespace="IATA",
        origin_code="FRA",
        destination_namespace="IATA",
        destination_code="ORD",
        service="STANDARD",
        basis="per_kg",
        min_qty=Decimal("0"),
        max_qty=Decimal("5000"),
        currency=rate_currency,
        unit_amount=unit_amount,
        minimum_charge=minimum_charge,
        effective_from=date(2026, 1, 1),
        effective_to=eff_to,
        priority=100,
        surcharge_rule_ref="SUR_GOLDEN",
        volumetric_divisor_ref="VOL_AIR_6000",
    )

    rules = {
        "VOL_AIR_6000": PricingRule(
            tenant_id=tenant_id,
            id=uuid.uuid4(),
            rule_ref="VOL_AIR_6000",
            rule_version="1.0.0",
            rule_kind="volumetric",
            status="approved",
            config_json={"divisor_cm3_per_kg": "6000", "require_volume": True},
            created_by_user_id=user_id,
            approved_by_user_id=user_id,
        ),
        "SUR_GOLDEN": PricingRule(
            tenant_id=tenant_id,
            id=uuid.uuid4(),
            rule_ref="SUR_GOLDEN",
            rule_version="1.0.0",
            rule_kind="surcharge",
            status="approved",
            config_json={
                "tax_rate": "0",
                "lines": [
                    {
                        "charge_code": "HANDLING",
                        "description": "Origin & destination handling",
                        "calc_type": "fixed",
                        "amount": "100.00",
                    },
                    {
                        "charge_code": "FIXED_FUEL",
                        "description": "Fixed fuel surcharge",
                        "calc_type": "fixed",
                        "amount": "50.00",
                    },
                    {
                        "charge_code": "MARKUP",
                        "description": "Configured standard markup",
                        "calc_type": "fixed",
                        "amount": "100.00",
                    },
                ],
            },
            created_by_user_id=user_id,
            approved_by_user_id=user_id,
        ),
        "FX_EUR_USD": PricingRule(
            tenant_id=tenant_id,
            id=uuid.uuid4(),
            rule_ref="FX_EUR_USD",
            rule_version="1.0.0",
            rule_kind="fx",
            status="approved",
            config_json={"pairs": {"EUR->USD": "1.10"}, "expires_on": "2026-12-31"},
            created_by_user_id=user_id,
            approved_by_user_id=user_id,
        ),
    }

    return inquiry_id, inq_rev, rv, [row], rules


def test_tc13_golden_1300_usd_air_pricing_fixture() -> None:
    """Reproduce exact 1300.00 USD deterministic air-freight pricing golden fixture."""
    inquiry_id, inq_rev, rv, rows, rules = _make_golden_fixtures()
    fixed_now = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)

    res1 = calculate_deterministic_quote(
        inquiry_id=inquiry_id,
        inquiry_rev=inq_rev,
        rate_version=rv,
        rate_rows=rows,
        rules_by_ref=rules,
        service="STANDARD",
        target_currency="USD",
        reference_now=fixed_now,
    )
    res2 = calculate_deterministic_quote(
        inquiry_id=inquiry_id,
        inquiry_rev=inq_rev,
        rate_version=rv,
        rate_rows=rows,
        rules_by_ref=rules,
        service="STANDARD",
        target_currency="USD",
        reference_now=fixed_now,
    )

    assert res1.input_snapshot["volumetric_kg"] == "250.00"
    assert Decimal(res1.input_snapshot["chargeable_qty"]) == Decimal("350")
    assert [format_money(ln.amount, "USD") for ln in res1.lines] == [
        "1050.00",
        "100.00",
        "50.00",
        "100.00",
    ]
    assert format_money(res1.subtotal, "USD") == "1300.00"
    assert format_money(res1.total, "USD") == "1300.00"
    assert res1.payload_hash == res2.payload_hash


def test_tc13_volumetric_wins_and_minimum_charge_floor() -> None:
    # Volumetric 3.0 m3 / 6000 = 500 kg > 350 kg gross -> Freight 500 * 3.00 = 1500.00
    inquiry_id, inq_rev, rv, rows, rules = _make_golden_fixtures(
        gross_weight=Decimal("350"),
        volume=Decimal("3.0"),
    )
    res_vol = calculate_deterministic_quote(
        inquiry_id=inquiry_id,
        inquiry_rev=inq_rev,
        rate_version=rv,
        rate_rows=rows,
        rules_by_ref=rules,
        service="STANDARD",
        target_currency="USD",
    )
    assert Decimal(res_vol.input_snapshot["chargeable_qty"]) == Decimal("500.00")
    assert format_money(res_vol.lines[0].amount, "USD") == "1500.00"
    assert format_money(res_vol.total, "USD") == "1750.00"

    # Low weight 10 kg (30.00 < minimum_charge 100.00) -> Freight floors at 100.00
    inquiry_id2, inq_rev2, rv2, rows2, rules2 = _make_golden_fixtures(
        gross_weight=Decimal("10"),
        volume=Decimal("0.05"),
    )
    res_min = calculate_deterministic_quote(
        inquiry_id=inquiry_id2,
        inquiry_rev=inq_rev2,
        rate_version=rv2,
        rate_rows=rows2,
        rules_by_ref=rules2,
        service="STANDARD",
        target_currency="USD",
    )
    assert format_money(res_min.lines[0].amount, "USD") == "100.00"
    assert format_money(res_min.total, "USD") == "350.00"


def test_tc13_half_cent_rounding_and_fx_conversion_controls() -> None:
    assert quantize_money(Decimal("10.005"), "USD") == Decimal("10.01")
    assert quantize_money(Decimal("10.004"), "USD") == Decimal("10.00")

    inquiry_id, inq_rev, rv, rows, rules = _make_golden_fixtures(rate_currency="EUR")

    # Without FX rule -> CURRENCY_MISMATCH
    with pytest.raises(PricingBlockedError) as exc_no_fx:
        calculate_deterministic_quote(
            inquiry_id=inquiry_id,
            inquiry_rev=inq_rev,
            rate_version=rv,
            rate_rows=rows,
            rules_by_ref=rules,
            service="STANDARD",
            target_currency="USD",
        )
    assert exc_no_fx.value.code == "CURRENCY_MISMATCH"

    # With approved FX_EUR_USD (1.10) -> 350 * 3.00 * 1.10 = 1155.00 freight + 250 = 1405.00
    res_fx = calculate_deterministic_quote(
        inquiry_id=inquiry_id,
        inquiry_rev=inq_rev,
        rate_version=rv,
        rate_rows=rows,
        rules_by_ref=rules,
        service="STANDARD",
        target_currency="USD",
        fx_rule_ref="FX_EUR_USD",
        reference_now=datetime(2026, 6, 10, tzinfo=UTC),
    )
    assert format_money(res_fx.lines[0].amount, "USD") == "1155.00"
    assert format_money(res_fx.total, "USD") == "1405.00"


def _fx_quote(*, now: datetime, rate_currency: str = "EUR") -> PricingCalculationResult:
    inquiry_id, inq_rev, rv, rows, rules = _make_golden_fixtures(rate_currency=rate_currency)
    rules["FX_EUR_USD"].config_json = {"pairs": {"EUR->USD": "1.10"}, "expires_on": "2026-06-20"}
    return calculate_deterministic_quote(
        inquiry_id=inquiry_id,
        inquiry_rev=inq_rev,
        rate_version=rv,
        rate_rows=rows,
        rules_by_ref=rules,
        service="STANDARD",
        target_currency="USD",
        fx_rule_ref="FX_EUR_USD",
        reference_now=now,
    )


def test_tc13_a_quote_records_its_currency_rule_and_never_outlives_it() -> None:
    result = _fx_quote(now=datetime(2026, 6, 10, tzinfo=UTC))
    assert result.expires_at.date() == date(2026, 6, 20)
    assert result.input_snapshot["fx_rule_ref"] == "FX_EUR_USD"
    assert result.input_snapshot["fx_rule_version"] == "1.0.0"
    assert result.rule_version.endswith("FX_EUR_USD:1.0.0")


def test_tc13_an_ended_currency_rate_is_refused_even_for_cargo_ready_earlier() -> None:
    # The cargo was ready on 15 June, before the rate ended on 20 June; today is after it.
    with pytest.raises(PricingBlockedError) as blocked:
        _fx_quote(now=datetime(2026, 6, 21, tzinfo=UTC))
    assert blocked.value.code == "FX_EXPIRED"


def test_tc13_a_selected_currency_rule_that_is_not_needed_changes_nothing() -> None:
    result = _fx_quote(now=datetime(2026, 6, 21, tzinfo=UTC), rate_currency="USD")
    assert format_money(result.total, "USD") == "1300.00"
    assert result.expires_at.date() == date(2026, 7, 5)
    assert "fx_rule_ref" not in result.input_snapshot


def test_tc12_blocks_missing_volume_expired_rate_and_draft_rate_version() -> None:
    # Missing volume with volumetric rule
    inq_id, inq_rev, rv, rows, rules = _make_golden_fixtures(volume=None)
    with pytest.raises(PricingBlockedError) as exc_vol:
        calculate_deterministic_quote(
            inquiry_id=inq_id,
            inquiry_rev=inq_rev,
            rate_version=rv,
            rate_rows=rows,
            rules_by_ref=rules,
            service="STANDARD",
            target_currency="USD",
        )
    assert exc_vol.value.code == "MISSING_VOLUME_FOR_VOLUMETRIC_RULE"

    # Expired rate on readiness_date
    inq_id2, inq_rev2, rv2, rows2, rules2 = _make_golden_fixtures(
        readiness_date=date(2027, 1, 10), eff_to=date(2026, 12, 31)
    )
    with pytest.raises(PricingBlockedError) as exc_exp:
        calculate_deterministic_quote(
            inquiry_id=inq_id2,
            inquiry_rev=inq_rev2,
            rate_version=rv2,
            rate_rows=rows2,
            rules_by_ref=rules2,
            service="STANDARD",
            target_currency="USD",
        )
    assert exc_exp.value.code == "RATE_EXPIRED"

    # Unpublished draft RateVersion
    inq_id3, inq_rev3, rv3, rows3, rules3 = _make_golden_fixtures(rate_status="draft")
    with pytest.raises(PricingBlockedError) as exc_draft:
        calculate_deterministic_quote(
            inquiry_id=inq_id3,
            inquiry_rev=inq_rev3,
            rate_version=rv3,
            rate_rows=rows3,
            rules_by_ref=rules3,
            service="STANDARD",
            target_currency="USD",
        )
    assert exc_draft.value.code == "RATE_VERSION_NOT_PUBLISHED"
