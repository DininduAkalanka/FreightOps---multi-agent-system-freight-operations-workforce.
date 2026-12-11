"""TC-14, TC-15 & TC-19 tests: distinct reviewer approval, hash binding, P0 export, audit."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from app.approvals.models import Approval
from app.audit.models import AuditEvent
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.database import build_session_factory
from app.organizations.models import Membership, User
from app.quotations.models import QuoteRevision
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants

_M5_CSV = (
    "rate_ref,carrier_ref,mode,origin_namespace,origin_code,destination_namespace,"
    "destination_code,service,basis,min_qty,max_qty,currency,unit_amount,minimum_charge,"
    "effective_from,effective_to,priority,surcharge_rule_ref,volumetric_divisor_ref\n"
    "AIR-M5-01,CARR-SYNTH,air,IATA,FRA,IATA,ORD,STANDARD,per_kg,0,5000,USD,3.00,100.00,"
    "2026-01-01,2026-12-31,100,SUR_M5,VOL_M5_6000\n"
)


def _seed_user(
    engine: Engine,
    settings: Settings,
    *,
    tenant_id: uuid.UUID,
    subject: str,
    email: str,
    role: str,
) -> uuid.UUID:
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
    return uid


def _bootstrap_firm_quote(
    client: TestClient,
    test_settings: Settings,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> dict[str, str]:
    mgr_id = _seed_user(
        sqlite_engine,
        test_settings,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="sub-m5-creator-mgr",
        email="m5-creator@alpha.example.invalid",
        role="manager",
    )
    rev_id = _seed_user(
        sqlite_engine,
        test_settings,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="sub-m5-reviewer",
        email="m5-reviewer@alpha.example.invalid",
        role="reviewer",
    )
    _seed_user(
        sqlite_engine,
        test_settings,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="sub-m5-pricing",
        email="m5-pricing@alpha.example.invalid",
        role="pricing_officer",
    )

    mgr_token = mock_oidc.issue_mock_token(
        subject="sub-m5-creator-mgr",
        email="m5-creator@alpha.example.invalid",
        display_name="Manager Creator",
        mfa_verified=True,
    )
    rev_token = mock_oidc.issue_mock_token(
        subject="sub-m5-reviewer",
        email="m5-reviewer@alpha.example.invalid",
        display_name="Reviewer",
        mfa_verified=True,
    )
    rev_no_mfa_token = mock_oidc.issue_mock_token(
        subject="sub-m5-reviewer",
        email="m5-reviewer@alpha.example.invalid",
        display_name="Reviewer No MFA",
        mfa_verified=False,
    )
    pricing_token = mock_oidc.issue_mock_token(
        subject="sub-m5-pricing",
        email="m5-pricing@alpha.example.invalid",
        display_name="Pricing",
        mfa_verified=True,
    )
    coord_token = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Coordinator",
        mfa_verified=True,
    )

    tid = str(seeded_tenants.tenant_a_id)
    h_mgr = {"Authorization": f"Bearer {mgr_token}", "X-Tenant-ID": tid}
    h_rev = {"Authorization": f"Bearer {rev_token}", "X-Tenant-ID": tid}
    h_pricing = {"Authorization": f"Bearer {pricing_token}", "X-Tenant-ID": tid}
    h_coord = {"Authorization": f"Bearer {coord_token}", "X-Tenant-ID": tid}

    assert (
        client.post(
            "/api/v1/pricing-rules",
            headers=h_pricing,
            json={
                "rule_ref": "VOL_M5_6000",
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
                "rule_ref": "SUR_M5",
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
        json={"name": "M5 Tariff", "csv_content": _M5_CSV},
    ).json()
    assert (
        client.post(
            f"/api/v1/rate-versions/{rv['id']}/publish",
            headers=h_rev,
            json={"expected_version": 1},
        ).status_code
        == 200
    )

    inq = client.post(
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
    assert (
        client.post(
            f"/api/v1/inquiries/{inq['id']}/confirm",
            headers=h_coord,
            json={"revision": 1, "expected_version": 1},
        ).status_code
        == 200
    )

    quote = client.post(
        "/api/v1/quotes",
        headers=h_mgr,
        json={
            "inquiry_id": inq["id"],
            "inquiry_revision": 1,
            "rate_version_id": rv["id"],
            "currency": "USD",
        },
    ).json()

    return {
        "mgr_id": str(mgr_id),
        "rev_id": str(rev_id),
        "mgr_token": mgr_token,
        "rev_token": rev_token,
        "rev_no_mfa_token": rev_no_mfa_token,
        "coord_token": coord_token,
        "quote_id": quote["id"],
        "payload_hash": quote["revisions"][0]["payload_hash"],
        "rate_version_id": rv["id"],
    }


def test_tc14_tc15_self_approval_mfa_hash_tamper_and_send_blocked(
    client: TestClient,
    test_settings: Settings,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    ctx_data = _bootstrap_firm_quote(
        client, test_settings, mock_oidc, sqlite_engine, seeded_tenants
    )
    tid = str(seeded_tenants.tenant_a_id)
    h_mgr = {"Authorization": f"Bearer {ctx_data['mgr_token']}", "X-Tenant-ID": tid}
    h_rev = {"Authorization": f"Bearer {ctx_data['rev_token']}", "X-Tenant-ID": tid}
    h_rev_nomfa = {"Authorization": f"Bearer {ctx_data['rev_no_mfa_token']}", "X-Tenant-ID": tid}

    # Draft quote cannot be exported yet
    pre_export = client.get(f"/api/v1/quotes/{ctx_data['quote_id']}/export", headers=h_mgr)
    assert pre_export.status_code == 422
    assert pre_export.json()["code"] == "QUOTE_NOT_APPROVED"

    # Submit revision 1
    sub = client.post(
        f"/api/v1/quotes/{ctx_data['quote_id']}/submit",
        headers=h_mgr,
        json={
            "revision": 1,
            "expected_version": 1,
            "expected_payload_hash": ctx_data["payload_hash"],
        },
    )
    assert sub.status_code == 201
    app_id = sub.json()["id"]
    assert sub.json()["decision"] == "pending"

    # Creator attempts self-approval -> 403 SELF_APPROVAL_FORBIDDEN
    self_dec = client.post(
        f"/api/v1/approvals/{app_id}/decision",
        headers=h_mgr,
        json={
            "decision": "approved",
            "reason": "Self approve attempt",
            "expected_payload_hash": ctx_data["payload_hash"],
            "expected_version": 1,
        },
    )
    assert self_dec.status_code == 403
    assert self_dec.json()["code"] == "SELF_APPROVAL_FORBIDDEN"

    # Distinct reviewer without MFA denied -> 403
    no_mfa = client.post(
        f"/api/v1/approvals/{app_id}/decision",
        headers=h_rev_nomfa,
        json={
            "decision": "approved",
            "reason": "Missing MFA",
            "expected_payload_hash": ctx_data["payload_hash"],
            "expected_version": 1,
        },
    )
    assert no_mfa.status_code == 403

    # Tampered/mismatched payload hash -> 409 PAYLOAD_HASH_MISMATCH
    bad_hash = client.post(
        f"/api/v1/approvals/{app_id}/decision",
        headers=h_rev,
        json={
            "decision": "approved",
            "reason": "Wrong payload hash check",
            "expected_payload_hash": "0" * 64,
            "expected_version": 1,
        },
    )
    assert bad_hash.status_code == 409
    assert bad_hash.json()["code"] == "PAYLOAD_HASH_MISMATCH"

    # P0 send endpoint always disabled -> 403 FEATURE_DISABLED_IN_P0
    send_res = client.post(f"/api/v1/quotes/{ctx_data['quote_id']}/send", headers=h_mgr)
    assert send_res.status_code == 403
    assert send_res.json()["code"] == "FEATURE_DISABLED_IN_P0"


def test_tc14_recalculate_supersedes_pending_and_reject_returns_to_draft(
    client: TestClient,
    test_settings: Settings,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    ctx_data = _bootstrap_firm_quote(
        client, test_settings, mock_oidc, sqlite_engine, seeded_tenants
    )
    tid = str(seeded_tenants.tenant_a_id)
    h_mgr = {"Authorization": f"Bearer {ctx_data['mgr_token']}", "X-Tenant-ID": tid}
    h_rev = {"Authorization": f"Bearer {ctx_data['rev_token']}", "X-Tenant-ID": tid}

    sub1 = client.post(
        f"/api/v1/quotes/{ctx_data['quote_id']}/submit",
        headers=h_mgr,
        json={"revision": 1, "expected_version": 1},
    ).json()

    # Recalculate while pending -> version 3, rev 2 draft, old approval superseded
    recalc = client.post(
        f"/api/v1/quotes/{ctx_data['quote_id']}/recalculate",
        headers=h_mgr,
        json={"expected_version": 2},
    )
    assert recalc.status_code == 200
    assert recalc.json()["current_revision"] == 2
    assert recalc.json()["status"] == "draft"

    old_app = client.get(f"/api/v1/approvals/{sub1['id']}", headers=h_rev).json()
    assert old_app["decision"] == "superseded"

    # Cannot approve superseded approval -> 409 APPROVAL_ALREADY_DECIDED
    stale_decide = client.post(
        f"/api/v1/approvals/{sub1['id']}/decision",
        headers=h_rev,
        json={
            "decision": "approved",
            "reason": "Stale approval check",
            "expected_payload_hash": ctx_data["payload_hash"],
            "expected_version": 2,
        },
    )
    assert stale_decide.status_code == 409

    # Submit rev 2 & reject -> returns quote status to draft, preserves rejected record
    rev2_hash = recalc.json()["revisions"][1]["payload_hash"]
    sub2 = client.post(
        f"/api/v1/quotes/{ctx_data['quote_id']}/submit",
        headers=h_mgr,
        json={"revision": 2, "expected_version": 3, "expected_payload_hash": rev2_hash},
    ).json()
    rej = client.post(
        f"/api/v1/approvals/{sub2['id']}/decision",
        headers=h_rev,
        json={
            "decision": "rejected",
            "reason": "Need verified margin sign-off",
            "expected_payload_hash": rev2_hash,
            "expected_version": 1,
        },
    )
    assert rej.status_code == 200
    assert rej.json()["decision"] == "rejected"
    q_after = client.get(f"/api/v1/quotes/{ctx_data['quote_id']}", headers=h_mgr).json()
    assert q_after["status"] == "draft"


def test_tc14_recalculating_an_approved_quote_withdraws_it_from_export(
    client: TestClient,
    test_settings: Settings,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    data = _bootstrap_firm_quote(client, test_settings, mock_oidc, sqlite_engine, seeded_tenants)
    tid = str(seeded_tenants.tenant_a_id)
    h_mgr = {"Authorization": f"Bearer {data['mgr_token']}", "X-Tenant-ID": tid}
    h_rev = {"Authorization": f"Bearer {data['rev_token']}", "X-Tenant-ID": tid}
    quote_url = f"/api/v1/quotes/{data['quote_id']}"
    approval = client.post(
        f"{quote_url}/submit", headers=h_mgr, json={"revision": 1, "expected_version": 1}
    ).json()
    decided = client.post(
        f"/api/v1/approvals/{approval['id']}/decision",
        headers=h_rev,
        json={
            "decision": "approved",
            "reason": "Totals verified",
            "expected_payload_hash": data["payload_hash"],
            "expected_version": 1,
        },
    )
    assert decided.status_code == 200
    assert client.get(f"{quote_url}/export", headers=h_mgr).status_code == 200

    # A reviewer may approve a quote but never change its price.
    body = {"expected_version": 3}
    assert client.post(f"{quote_url}/recalculate", headers=h_rev, json=body).status_code == 403

    recalc = client.post(f"{quote_url}/recalculate", headers=h_mgr, json=body)
    assert recalc.status_code == 200
    assert (recalc.json()["status"], recalc.json()["current_revision"]) == ("draft", 2)
    blocked = client.get(f"{quote_url}/export", headers=h_mgr)
    assert (blocked.status_code, blocked.json()["code"]) == (422, "QUOTE_NOT_APPROVED")


def test_tc15_tc19_approved_export_revoked_reviewer_and_expiry_blocks(
    client: TestClient,
    test_settings: Settings,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    ctx_data = _bootstrap_firm_quote(
        client, test_settings, mock_oidc, sqlite_engine, seeded_tenants
    )
    tid = str(seeded_tenants.tenant_a_id)
    h_mgr = {"Authorization": f"Bearer {ctx_data['mgr_token']}", "X-Tenant-ID": tid}
    h_rev = {"Authorization": f"Bearer {ctx_data['rev_token']}", "X-Tenant-ID": tid}
    h_coord = {"Authorization": f"Bearer {ctx_data['coord_token']}", "X-Tenant-ID": tid}

    sub = client.post(
        f"/api/v1/quotes/{ctx_data['quote_id']}/submit",
        headers=h_mgr,
        json={"revision": 1, "expected_version": 1},
    ).json()

    app_ok = client.post(
        f"/api/v1/approvals/{sub['id']}/decision",
        headers=h_rev,
        json={
            "decision": "approved",
            "reason": "Verified rate snapshot and totals",
            "expected_payload_hash": ctx_data["payload_hash"],
            "expected_version": 1,
        },
    )
    assert app_ok.status_code == 200
    assert app_ok.json()["decision"] == "approved"

    # Export succeeds cleanly for approved non-expired current revision
    exp_res = client.get(f"/api/v1/quotes/{ctx_data['quote_id']}/export", headers=h_coord)
    assert exp_res.status_code == 200
    exp_data = exp_res.json()
    assert exp_data["total"] == "1300.00"
    assert exp_data["outbound_send_enabled"] is False
    assert exp_data["payload_hash"] == ctx_data["payload_hash"]

    # Audit completeness check (TC-19)
    sf = build_session_factory(sqlite_engine)
    with sf() as db:
        actions = list(
            db.scalars(
                select(AuditEvent.action).where(AuditEvent.tenant_id == seeded_tenants.tenant_a_id)
            ).all()
        )
        assert "quote.submitted" in actions
        assert "approval.approved" in actions
        assert "quote.exported" in actions

        # Revoke reviewer membership -> export blocked (403 APPROVER_MEMBERSHIP_REVOKED)
        rev_uuid = uuid.UUID(ctx_data["rev_id"])
        mem = db.scalar(
            select(Membership).where(
                Membership.tenant_id == seeded_tenants.tenant_a_id,
                Membership.user_id == rev_uuid,
            )
        )
        assert mem is not None
        mem.status = "revoked"
        db.commit()

    revoked_exp = client.get(f"/api/v1/quotes/{ctx_data['quote_id']}/export", headers=h_coord)
    assert revoked_exp.status_code == 403
    assert revoked_exp.json()["code"] == "APPROVER_MEMBERSHIP_REVOKED"

    # Restore membership and backdate expiry -> export blocked (422 APPROVAL_EXPIRED)
    with sf() as db:
        rev_uuid = uuid.UUID(ctx_data["rev_id"])
        mem = db.scalar(
            select(Membership).where(
                Membership.tenant_id == seeded_tenants.tenant_a_id,
                Membership.user_id == rev_uuid,
            )
        )
        assert mem is not None
        mem.status = "active"
        past = datetime.now(tz=UTC) - timedelta(days=1)
        qrev = db.scalar(
            select(QuoteRevision).where(
                QuoteRevision.tenant_id == seeded_tenants.tenant_a_id,
                QuoteRevision.quote_id == uuid.UUID(ctx_data["quote_id"]),
            )
        )
        app_row = db.scalar(
            select(Approval).where(
                Approval.tenant_id == seeded_tenants.tenant_a_id,
                Approval.id == uuid.UUID(sub["id"]),
            )
        )
        assert qrev is not None and app_row is not None
        qrev.expires_at = past
        app_row.expires_at = past
        db.commit()

    exp_expired = client.get(f"/api/v1/quotes/{ctx_data['quote_id']}/export", headers=h_coord)
    assert exp_expired.status_code == 422
    assert exp_expired.json()["code"] == "APPROVAL_EXPIRED"
