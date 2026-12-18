"""M4 API tests: quotes creation, idempotency, clarification draft, recalculate, isolation."""

from __future__ import annotations

import uuid

from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.database import build_session_factory
from app.core.idempotency import IdempotencyRecord
from app.organizations.models import Membership, User
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants

_GOLDEN_CSV = (
    "rate_ref,carrier_ref,mode,origin_namespace,origin_code,destination_namespace,"
    "destination_code,service,basis,min_qty,max_qty,currency,unit_amount,minimum_charge,"
    "effective_from,effective_to,priority,surcharge_rule_ref,volumetric_divisor_ref\n"
    "AIR-GOLDEN,CARR-SYNTH,air,IATA,FRA,IATA,ORD,STANDARD,per_kg,0,5000,USD,3.00,100.00,"
    "2026-01-01,2099-12-31,100,SUR_GOLDEN,VOL_AIR_6000\n"
)


def _create_member(
    engine: Engine,
    settings: Settings,
    *,
    tenant_id: uuid.UUID,
    subject: str,
    email: str,
    role: str,
) -> None:
    sf = build_session_factory(engine)
    uid = uuid.uuid4()
    with sf() as db:
        db.add(
            User(
                id=uid,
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
                user_id=uid,
                role=role,
                status="active",
            )
        )
        db.commit()


def test_m4_quotes_api_golden_idempotency_recalculate_and_clarification(
    client: TestClient,
    test_settings: Settings,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    _create_member(
        sqlite_engine,
        test_settings,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="sub-pricing-api",
        email="pricing-api@alpha.example.invalid",
        role="pricing_officer",
    )
    _create_member(
        sqlite_engine,
        test_settings,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="sub-reviewer-api",
        email="reviewer-api@alpha.example.invalid",
        role="reviewer",
    )
    _create_member(
        sqlite_engine,
        test_settings,
        tenant_id=seeded_tenants.tenant_b_id,
        subject="sub-coord-b",
        email="coord@beta.example.invalid",
        role="coordinator",
    )

    coord_token = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Coord",
        mfa_verified=True,
    )
    pricing_token = mock_oidc.issue_mock_token(
        subject="sub-pricing-api",
        email="pricing-api@alpha.example.invalid",
        display_name="Pricing",
        mfa_verified=True,
    )
    rev_token = mock_oidc.issue_mock_token(
        subject="sub-reviewer-api",
        email="reviewer-api@alpha.example.invalid",
        display_name="Reviewer",
        mfa_verified=True,
    )
    coord_b_token = mock_oidc.issue_mock_token(
        subject="sub-coord-b",
        email="coord@beta.example.invalid",
        display_name="Coord B",
        mfa_verified=True,
    )

    h_coord = {
        "Authorization": f"Bearer {coord_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }
    h_pricing = {
        "Authorization": f"Bearer {pricing_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }
    h_rev = {
        "Authorization": f"Bearer {rev_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }
    h_coord_b = {
        "Authorization": f"Bearer {coord_b_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_b_id),
    }

    # 1. Setup rules + published rate version
    assert (
        client.post(
            "/api/v1/pricing-rules",
            headers=h_pricing,
            json={
                "rule_ref": "VOL_AIR_6000",
                "rule_kind": "volumetric",
                "config_json": {"divisor_cm3_per_kg": "6000", "require_volume": True},
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/pricing-rules",
            headers=h_pricing,
            json={
                "rule_ref": "SUR_GOLDEN",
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
        ).status_code
        == 201
    )
    for rule in client.get("/api/v1/pricing-rules", headers=h_rev).json():
        approved = client.post(f"/api/v1/pricing-rules/{rule['id']}/approve", headers=h_rev)
        assert approved.status_code == 200
    rv = client.post(
        "/api/v1/rate-imports",
        headers=h_pricing,
        json={"name": "Golden Tariff", "csv_content": _GOLDEN_CSV},
    ).json()
    pub = client.post(
        f"/api/v1/rate-versions/{rv['id']}/publish",
        headers=h_rev,
        json={"expected_version": 1},
    )
    assert pub.status_code == 200

    # 2. Create manual inquiry missing confirmation -> blocked if not confirmed
    inq_unconfirmed = client.post(
        "/api/v1/inquiries",
        headers=h_coord,
        json={
            "mode": "air",
            "origin_namespace": "IATA",
            "origin_code": "FRA",
            "destination_namespace": "IATA",
            "destination_code": "ORD",
            "gross_weight": "350",
            "weight_unit": "kg",
            "volume": "1.5",
            "volume_unit": "cbm",
            "readiness_date": "2026-06-15",
        },
    ).json()
    inq_id = inq_unconfirmed["id"]

    blocked_unconfirmed = client.post(
        "/api/v1/quotes",
        headers=h_coord,
        json={"inquiry_id": inq_id, "inquiry_revision": 1, "rate_version_id": rv["id"]},
    )
    assert blocked_unconfirmed.status_code == 422
    assert blocked_unconfirmed.json()["code"] == "INQUIRY_NOT_CONFIRMED"

    # Confirm inquiry revision 1
    assert (
        client.post(
            f"/api/v1/inquiries/{inq_id}/confirm",
            headers=h_coord,
            json={"revision": 1, "expected_version": 1},
        ).status_code
        == 200
    )

    # 3. Create quote with Idempotency-Key -> reproduces 1300.00 USD
    q_payload = {
        "inquiry_id": inq_id,
        "inquiry_revision": 1,
        "rate_version_id": rv["id"],
        "currency": "USD",
    }
    q_res = client.post(
        "/api/v1/quotes",
        headers={**h_coord, "Idempotency-Key": "quote-golden-1"},
        json=q_payload,
    )
    assert q_res.status_code == 201
    q_data = q_res.json()
    quote_id = q_data["id"]
    assert q_data["revisions"][0]["total"] == "1300.00"
    assert len(q_data["revisions"][0]["lines"]) == 4

    # Idempotency replay returns same quote; mismatch returns 409
    q_replay = client.post(
        "/api/v1/quotes",
        headers={**h_coord, "Idempotency-Key": "quote-golden-1"},
        json=q_payload,
    )
    assert q_replay.status_code == 201
    assert q_replay.json()["id"] == quote_id
    # Only the quote's ID is kept for the key, never a copy of its prices.
    with build_session_factory(sqlite_engine)() as db:
        kept = db.scalars(
            select(IdempotencyRecord.response_body).where(
                IdempotencyRecord.route == "POST:/api/v1/quotes"
            )
        ).all()
    assert kept == [{"id": quote_id}]

    q_conflict = client.post(
        "/api/v1/quotes",
        headers={**h_coord, "Idempotency-Key": "quote-golden-1"},
        json={**q_payload, "currency": "EUR"},
    )
    assert q_conflict.status_code == 409

    # 4. Cross-tenant GET returns 404
    assert client.get(f"/api/v1/quotes/{quote_id}", headers=h_coord_b).status_code == 404

    # 5. Correct inquiry weight to 400 kg, confirm rev 2, recalculate quote -> revision 2 = 1450.00
    patch_inq = client.patch(
        f"/api/v1/inquiries/{inq_id}",
        headers={**h_coord, "If-Match": "2"},
        json={
            "correction_reason": "Shipper increased weight",
            "gross_weight": "400",
            "weight_unit": "kg",
        },
    )
    assert patch_inq.status_code == 200
    assert (
        client.post(
            f"/api/v1/inquiries/{inq_id}/confirm",
            headers=h_coord,
            json={"revision": 2, "expected_version": 3},
        ).status_code
        == 200
    )

    recalc = client.post(
        f"/api/v1/quotes/{quote_id}/recalculate",
        headers=h_coord,
        json={"expected_version": 1, "inquiry_revision": 2},
    )
    assert recalc.status_code == 200
    r_data = recalc.json()
    assert r_data["current_revision"] == 2
    assert r_data["revisions"][0]["total"] == "1300.00"
    assert r_data["revisions"][1]["total"] == "1450.00"

    # Stale recalculate fails 409
    assert (
        client.post(
            f"/api/v1/quotes/{quote_id}/recalculate",
            headers=h_coord,
            json={"expected_version": 1, "inquiry_revision": 2},
        ).status_code
        == 409
    )

    # 6. Clarification draft when volume is missing (FR-14, TC-12)
    inq_no_vol = client.post(
        "/api/v1/inquiries",
        headers=h_coord,
        json={
            "mode": "air",
            "origin_namespace": "IATA",
            "origin_code": "FRA",
            "destination_namespace": "IATA",
            "destination_code": "ORD",
            "gross_weight": "350",
            "weight_unit": "kg",
            "readiness_date": "2026-06-15",
        },
    ).json()
    client.post(
        f"/api/v1/inquiries/{inq_no_vol['id']}/confirm",
        headers=h_coord,
        json={"revision": 1, "expected_version": 1},
    )
    clar_res = client.post(
        "/api/v1/quotes",
        headers=h_coord,
        json={
            "inquiry_id": inq_no_vol["id"],
            "inquiry_revision": 1,
            "rate_version_id": rv["id"],
            "allow_clarification_draft": True,
        },
    )
    assert clar_res.status_code == 201
    clar = clar_res.json()
    assert clar["status"] == "clarification"
    assert clar["revisions"][0]["total"] == "0.00"
    assert clar["revisions"][0]["lines"] == []
    assert "MISSING_VOLUME_FOR_VOLUMETRIC_RULE" in clar["revisions"][0]["draft_text"]
