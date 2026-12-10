"""TC-16, TC-18 & TC-22 tests: customers, manual shipments, quota dedupe, and metrics."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from app.audit.models import AuditEvent
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.database import build_session_factory
from app.documents.models import StoredObject
from app.inbox.models import Email
from app.usage.service import reserve_usage_event
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants


def _seed_email(engine: Engine, *, tenant_id: uuid.UUID, subject: str, body: str) -> uuid.UUID:
    sf = build_session_factory(engine)
    obj_id = uuid.uuid4()
    email_id = uuid.uuid4()
    now = datetime.now(tz=UTC)
    with sf() as db:
        db.add(
            StoredObject(
                tenant_id=tenant_id,
                id=obj_id,
                object_key=f"tenants/{tenant_id}/raw/{obj_id}.eml",
                sha256="e" * 64,
                size_bytes=len(body),
                declared_mime="message/rfc822",
                detected_mime="message/rfc822",
                scan_state="clean",
                retention_deadline=now + timedelta(days=30),
            )
        )
        db.flush()
        db.add(
            Email(
                tenant_id=tenant_id,
                id=email_id,
                provider="mock_forwarding",
                account_id="acct-alpha",
                provider_event_id=f"evt-{email_id}",
                message_id=f"m6-{email_id}@alpha.example.invalid",
                received_at=now,
                sender="shipper@alpha-cust.example.invalid",
                recipient_alias="quotes@alpha.example.invalid",
                subject=subject,
                sanitized_text_preview=body,
                raw_object_id=obj_id,
                classification="pending",
                scan_state="clean",
            )
        )
        db.commit()
    return email_id


def test_tc16_customer_and_manual_shipment_optimistic_concurrency(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    coord_token = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Coord",
        mfa_verified=True,
    )
    admin_b_token = mock_oidc.issue_mock_token(
        subject="sub-admin-b",
        email="admin@beta.example.invalid",
        display_name="Beta Admin",
        mfa_verified=True,
    )
    h_a = {
        "Authorization": f"Bearer {coord_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }

    cust = client.post(
        "/api/v1/customers",
        headers=h_a,
        json={
            "name": "Nordic Steel Synthetic",
            "external_ref": "CUST-NORD-1",
            "contact_email": "logistics@nordic.example.invalid",
        },
    )
    assert cust.status_code == 201
    cust_id = cust.json()["id"]

    # Cross-tenant customer access blocked (403 for unmembered or 404 across tenants)
    assert (
        client.get(
            f"/api/v1/customers/{cust_id}",
            headers={
                "Authorization": f"Bearer {admin_b_token}",
                "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
            },
        ).status_code
        == 403
    )

    sh = client.post(
        "/api/v1/shipments",
        headers=h_a,
        json={
            "customer_id": cust_id,
            "external_ref": "SHP-2026-001",
            "mode": "ocean",
            "origin_code": "NLRTM",
            "destination_code": "DEHAM",
        },
    )
    assert sh.status_code == 201
    sh_id = sh.json()["id"]
    assert sh.json()["status"] == "planned"

    # Valid transition planned -> booked
    p1 = client.patch(
        f"/api/v1/shipments/{sh_id}",
        headers={**h_a, "If-Match": "1"},
        json={"expected_version": 1, "status": "booked"},
    )
    assert p1.status_code == 200
    assert p1.json()["status"] == "booked"
    assert p1.json()["version"] == 2

    # Stale update fails 409
    stale = client.patch(
        f"/api/v1/shipments/{sh_id}",
        headers=h_a,
        json={"expected_version": 1, "status": "in_transit"},
    )
    assert stale.status_code == 409

    # Invalid jump booked -> closed fails 422
    bad_jump = client.patch(
        f"/api/v1/shipments/{sh_id}",
        headers=h_a,
        json={"expected_version": 2, "status": "closed"},
    )
    assert bad_jump.status_code == 422
    assert bad_jump.json()["code"] == "INVALID_SHIPMENT_TRANSITION"


def test_tc22_usage_summary_totals_every_event_beyond_the_listed_page(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    """The limit display must count all usage, not only the latest 100 listed events."""
    token = mock_oidc.issue_mock_token(
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Alpha Admin",
        mfa_verified=True,
    )
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }
    limit_res = client.put(
        "/api/v1/usage/quota", headers=headers, json={"monthly_ai_limit": 105}
    )
    assert limit_res.status_code == 200

    with build_session_factory(sqlite_engine)() as db:
        for i in range(105):
            reserve_usage_event(
                db,
                tenant_id=seeded_tenants.tenant_a_id,
                source_event_id=f"bulk-evt-{i}",
                metric="ai_extraction",
            )
        # Another tenant's usage must never be added to this tenant's total.
        reserve_usage_event(
            db,
            tenant_id=seeded_tenants.tenant_b_id,
            source_event_id="other-tenant-evt",
            metric="ai_extraction",
        )
        db.commit()

    res = client.get("/api/v1/usage", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert len(body["events"]) == 100
    assert body["used_this_period"] == 105
    assert body["remaining_this_period"] == 0
    assert body["quota_exceeded"] is True


def test_tc22_usage_dedupe_quota_pause_and_manual_fallback(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    admin_a_token = mock_oidc.issue_mock_token(
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Alpha Admin",
        mfa_verified=True,
    )
    coord_token = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Coord",
        mfa_verified=True,
    )
    h_admin = {
        "Authorization": f"Bearer {admin_a_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }
    h_coord = {
        "Authorization": f"Bearer {coord_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }

    # Set monthly AI limit to 1
    q_res = client.put(
        "/api/v1/usage/quota",
        headers=h_admin,
        json={"monthly_ai_limit": 1},
    )
    assert q_res.status_code == 200
    assert q_res.json()["monthly_ai_limit"] == 1

    # Deduplication check: same source_event_id twice charges once only
    sf = build_session_factory(sqlite_engine)
    with sf() as db:
        r1 = reserve_usage_event(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            source_event_id="dup-evt-1",
            metric="ai_extraction",
            amount=1,
        )
        r2 = reserve_usage_event(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            source_event_id="dup-evt-1",
            metric="ai_extraction",
            amount=1,
        )
        db.commit()
        assert r1.deduplicated is False
        assert r2.deduplicated is True
        assert r2.used_this_period == 1

    # Quota is now exhausted (1/1): new AI email extraction returns 429
    email_id = _seed_email(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="RFQ blocked by quota",
        body="Ocean freight CNSHA to USLAX 500 kg.",
    )
    ext_429 = client.post(f"/api/v1/emails/{email_id}/extract", headers=h_coord)
    assert ext_429.status_code == 429
    assert ext_429.json()["code"] == "AI_QUOTA_EXCEEDED"

    # Manual inquiry entry continues working cleanly when AI quota is exhausted!
    manual_res = client.post(
        "/api/v1/inquiries",
        headers=h_coord,
        json={
            "email_id": str(email_id),
            "mode": "ocean",
            "origin_namespace": "UNLOCODE",
            "origin_code": "CNSHA",
            "destination_namespace": "UNLOCODE",
            "destination_code": "USLAX",
            "gross_weight": "500",
            "weight_unit": "kg",
        },
    )
    assert manual_res.status_code == 201

    with sf() as db:
        actions = list(
            db.scalars(
                select(AuditEvent.action).where(AuditEvent.tenant_id == seeded_tenants.tenant_a_id)
            ).all()
        )
        assert "usage.quota_updated" in actions
        assert "usage.quota_exceeded" in actions


def test_tc18_reproducible_tenant_scoped_metrics(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    coord_token = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Coord",
        mfa_verified=True,
    )
    admin_b_token = mock_oidc.issue_mock_token(
        subject="sub-admin-b",
        email="admin@beta.example.invalid",
        display_name="Beta Admin",
        mfa_verified=True,
    )
    h_a = {
        "Authorization": f"Bearer {coord_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }
    h_b = {
        "Authorization": f"Bearer {admin_b_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_b_id),
    }

    _seed_email(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="RFQ Metric 1",
        body="Air freight FRA to ORD 200 kg.",
    )
    client.post(
        "/api/v1/inquiries",
        headers=h_a,
        json={"mode": "air", "origin_code": "FRA", "destination_code": "ORD"},
    )

    m_a = client.get("/api/v1/metrics", headers=h_a)
    assert m_a.status_code == 200
    assert m_a.json()["emails_total"] == 1
    assert m_a.json()["inquiries_by_status"]["needs_review"] == 1

    # Tenant B remains completely isolated at 0
    m_b = client.get("/api/v1/metrics", headers=h_b)
    assert m_b.status_code == 200
    assert m_b.json()["emails_total"] == 0
    assert m_b.json()["inquiries_by_status"] == {}
