"""TC-11 & SEC-08 tests: CSV rate import validation, formula guard, overlaps, distinct publish."""

from __future__ import annotations

import uuid

from app.audit.models import AuditEvent
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.database import build_session_factory
from app.organizations.models import Membership, User
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants

_VALID_CSV = (
    "rate_ref,carrier_ref,mode,origin_namespace,origin_code,destination_namespace,"
    "destination_code,service,basis,min_qty,max_qty,currency,unit_amount,minimum_charge,"
    "effective_from,effective_to,priority,surcharge_rule_ref,volumetric_divisor_ref\n"
    "AIR-FRA-ORD-1,CARR-LUFT,air,IATA,FRA,IATA,ORD,STANDARD,per_kg,0,1000,USD,3.00,100.00,"
    "2026-01-01,2026-12-31,100,SUR_GOLDEN,VOL_AIR_6000\n"
)


def _add_tenant_user_and_role(
    engine: Engine,
    settings: Settings,
    *,
    tenant_id: uuid.UUID,
    subject: str,
    email: str,
    role: str,
) -> uuid.UUID:
    sf = build_session_factory(engine)
    user_id = uuid.uuid4()
    with sf() as db:
        db.add(
            User(
                id=user_id,
                issuer=settings.oidc_issuer_url,
                subject=subject,
                email=email,
                display_name=role,
            )
        )
        db.flush()
        db.add(
            Membership(
                tenant_id=tenant_id,
                id=uuid.uuid4(),
                user_id=user_id,
                role=role,
                status="active",
            )
        )
        db.commit()
    return user_id


def test_tc11_valid_csv_import_and_distinct_reviewer_publish(
    client: TestClient,
    test_settings: Settings,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    _add_tenant_user_and_role(
        sqlite_engine,
        test_settings,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="sub-manager-creator",
        email="mgr-creator@alpha.example.invalid",
        role="manager",
    )
    reviewer_id = _add_tenant_user_and_role(
        sqlite_engine,
        test_settings,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="sub-reviewer-a",
        email="rev@alpha.example.invalid",
        role="reviewer",
    )

    mgr_token = mock_oidc.issue_mock_token(
        subject="sub-manager-creator",
        email="mgr-creator@alpha.example.invalid",
        display_name="manager",
        mfa_verified=True,
    )
    rev_token = mock_oidc.issue_mock_token(
        subject="sub-reviewer-a",
        email="rev@alpha.example.invalid",
        display_name="reviewer",
        mfa_verified=True,
    )
    mgr_headers = {
        "Authorization": f"Bearer {mgr_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }
    rev_headers = {
        "Authorization": f"Bearer {rev_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }

    # 1. Seed volumetric & surcharge pricing rules
    r1 = client.post(
        "/api/v1/pricing-rules",
        headers=mgr_headers,
        json={
            "rule_ref": "VOL_AIR_6000",
            "rule_version": "1.0.0",
            "rule_kind": "volumetric",
            "config_json": {"divisor_cm3_per_kg": "6000", "require_volume": True},
        },
    )
    assert r1.status_code == 201
    r2 = client.post(
        "/api/v1/pricing-rules",
        headers=mgr_headers,
        json={
            "rule_ref": "SUR_GOLDEN",
            "rule_version": "1.0.0",
            "rule_kind": "surcharge",
            "config_json": {
                "tax_rate": "0",
                "lines": [
                    {"charge_code": "HANDLING", "calc_type": "fixed", "amount": "100.00"},
                    {"charge_code": "FIXED_FUEL", "calc_type": "fixed", "amount": "50.00"},
                    {"charge_code": "MARKUP", "calc_type": "fixed", "amount": "100.00"},
                ],
            },
        },
    )
    assert r2.status_code == 201
    for created in (r1, r2):
        assert created.json()["status"] == "draft"
        approve_url = f"/api/v1/pricing-rules/{created.json()['id']}/approve"
        assert client.post(approve_url, headers=rev_headers).status_code == 200

    # 2. Import valid CSV into draft RateVersion
    imp = client.post(
        "/api/v1/rate-imports",
        headers=mgr_headers,
        json={"name": "Q4 Air Tariff", "csv_content": _VALID_CSV},
    )
    assert imp.status_code == 201
    rv = imp.json()
    rv_id = rv["id"]
    assert rv["status"] == "draft"
    assert len(rv["content_hash"]) == 64
    assert len(rv["rows"]) == 1

    # 3. Creator self-publish denied (403 SELF_APPROVAL_FORBIDDEN)
    self_pub = client.post(
        f"/api/v1/rate-versions/{rv_id}/publish",
        headers=mgr_headers,
        json={"expected_version": 1},
    )
    assert self_pub.status_code == 403
    assert self_pub.json()["code"] == "SELF_APPROVAL_FORBIDDEN"

    # 4. Distinct reviewer publishes cleanly
    ok_pub = client.post(
        f"/api/v1/rate-versions/{rv_id}/publish",
        headers=rev_headers,
        json={"expected_version": 1},
    )
    assert ok_pub.status_code == 200
    pub_data = ok_pub.json()
    assert pub_data["status"] == "published"
    assert pub_data["approved_by_user_id"] == str(reviewer_id)
    assert pub_data["version"] == 2

    # 5. Re-publishing immutable published version rejected (409)
    dup_pub = client.post(
        f"/api/v1/rate-versions/{rv_id}/publish",
        headers=rev_headers,
        json={"expected_version": 2},
    )
    assert dup_pub.status_code == 409

    # Audit log checks
    sf = build_session_factory(sqlite_engine)
    with sf() as db:
        actions = list(
            db.scalars(
                select(AuditEvent.action).where(AuditEvent.tenant_id == seeded_tenants.tenant_a_id)
            ).all()
        )
        assert "rate_version.imported" in actions
        assert "rate_version.publish_denied" in actions
        assert "rate_version.published" in actions


def test_tc11_rejects_formula_injection_overlaps_currency_and_invalid_dates(
    client: TestClient,
    test_settings: Settings,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    _add_tenant_user_and_role(
        sqlite_engine,
        test_settings,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="sub-pricing-a",
        email="pricing@alpha.example.invalid",
        role="pricing_officer",
    )
    pricing_token = mock_oidc.issue_mock_token(
        subject="sub-pricing-a",
        email="pricing@alpha.example.invalid",
        display_name="pricing",
        mfa_verified=True,
    )
    headers = {
        "Authorization": f"Bearer {pricing_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }

    # Formula injection blocked
    formula_csv = (
        "rate_ref,carrier_ref,mode,origin_namespace,origin_code,destination_namespace,"
        "destination_code,service,basis,min_qty,max_qty,currency,unit_amount,minimum_charge,"
        "effective_from,effective_to\n"
        "=CMD|'/C calc'!A0,CARR-1,air,IATA,FRA,IATA,ORD,STANDARD,per_kg,0,1000,USD,3.00,100,"
        "2026-01-01,2026-12-31\n"
    )
    res_formula = client.post(
        "/api/v1/rate-imports",
        headers=headers,
        json={"name": "Malicious CSV", "csv_content": formula_csv},
    )
    assert res_formula.status_code == 422

    # Overlapping bands + unknown currency + inverted dates blocked atomically
    bad_csv = (
        "rate_ref,carrier_ref,mode,origin_namespace,origin_code,destination_namespace,"
        "destination_code,service,basis,min_qty,max_qty,currency,unit_amount,minimum_charge,"
        "effective_from,effective_to\n"
        "R1,C1,air,IATA,FRA,IATA,ORD,STANDARD,per_kg,0,500,USD,3.00,100,2026-01-01,2026-12-31\n"
        "R2,C1,air,IATA,FRA,IATA,ORD,STANDARD,per_kg,400,900,USD,2.50,100,2026-06-01,2026-12-31\n"
        "R3,C1,air,IATA,FRA,IATA,ORD,STANDARD,per_kg,0,100,XYZ,-5,100,2026-12-31,2026-01-01\n"
    )
    res_bad = client.post(
        "/api/v1/rate-imports",
        headers=headers,
        json={"name": "Invalid Bands", "csv_content": bad_csv},
    )
    assert res_bad.status_code == 422
    assert len(res_bad.json()["errors"]) >= 3

    # Verify zero draft RateVersions were committed
    list_res = client.get("/api/v1/rate-versions", headers=headers)
    assert list_res.status_code == 200
    assert list_res.json()["items"] == []
