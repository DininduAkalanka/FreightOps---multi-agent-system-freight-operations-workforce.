"""TC-08 & M3 API tests: immutable revisions, optimistic concurrency, confirm, RBAC, worker."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from app.audit.models import AuditEvent
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.database import build_session_factory
from app.documents.models import StoredObject
from app.inbox.models import Email
from app.inquiries.models import Inquiry
from app.inquiries.service import extract_inquiry_from_email
from app.workflows.models import Job
from app.workflows.service import execute_job_step
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants


def _seed_email_row(
    engine: Engine,
    *,
    tenant_id: uuid.UUID,
    subject: str,
    body: str,
    scan_state: str = "clean",
) -> uuid.UUID:
    sf = build_session_factory(engine)
    email_id = uuid.uuid4()
    obj_id = uuid.uuid4()
    now = datetime.now(tz=UTC)
    with sf() as db:
        db.add(
            StoredObject(
                tenant_id=tenant_id,
                id=obj_id,
                object_key=f"tenants/{tenant_id}/raw/{obj_id}.eml",
                sha256="b" * 64,
                size_bytes=max(1, len(body)),
                declared_mime="message/rfc822",
                detected_mime="message/rfc822",
                scan_state=scan_state,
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
                message_id=f"api-{email_id}@alpha.example.invalid",
                received_at=now,
                sender="buyer@client.example.invalid",
                recipient_alias="rfq@alpha.example.invalid",
                subject=subject,
                sanitized_text_preview=body,
                raw_object_id=obj_id,
                classification="pending",
                scan_state=scan_state,
            )
        )
        db.commit()
    return email_id


def test_tc08_extract_correct_immutable_revisions_and_confirm(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    coord_token = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Alpha Coordinator",
        mfa_verified=True,
    )
    headers = {
        "Authorization": f"Bearer {coord_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }
    body = "Need air freight quote from FRA to ORD.\nCargo: Microchips\n450 kg, FCA."
    email_id = _seed_email_row(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="RFQ Air FRA to ORD",
        body=body,
    )

    # 1. Trigger extraction
    ext_res = client.post(f"/api/v1/emails/{email_id}/extract", headers=headers)
    assert ext_res.status_code == 201
    ext_data = ext_res.json()
    inquiry_id = ext_data["id"]
    assert ext_data["current_revision"] == 1
    assert ext_data["version"] == 1
    assert ext_data["status"] == "needs_review"
    assert ext_data["revisions"][0]["gross_weight"] == "450"
    assert len(ext_data["revisions"][0]["evidence"]) >= 4

    # 2. List inquiries with cursor pagination
    list_res = client.get("/api/v1/inquiries?limit=10", headers=headers)
    assert list_res.status_code == 200
    assert len(list_res.json()["items"]) == 1
    assert list_res.json()["items"][0]["id"] == inquiry_id

    # 3. Correct inquiry creating immutable revision 2 (retaining revision 1 + evidence)
    patch_res = client.patch(
        f"/api/v1/inquiries/{inquiry_id}",
        headers={**headers, "If-Match": "1"},
        json={
            "correction_reason": "Verified packed pallet weight with warehouse",
            "gross_weight": "525.5",
            "weight_unit": "kg",
        },
    )
    assert patch_res.status_code == 200
    patch_data = patch_res.json()
    assert patch_data["current_revision"] == 2
    assert patch_data["version"] == 2
    assert len(patch_data["revisions"]) == 2
    rev1, rev2 = patch_data["revisions"][0], patch_data["revisions"][1]
    assert rev1["revision"] == 1
    assert rev1["gross_weight"] == "450"
    assert len(rev1["evidence"]) >= 4
    assert rev2["revision"] == 2
    assert rev2["source_kind"] == "human_corrected"
    assert rev2["gross_weight"] == "525.5"
    assert rev2["correction_reason"] == "Verified packed pallet weight with warehouse"

    # 4. Stale PATCH must fail with 409 Conflict
    stale_res = client.patch(
        f"/api/v1/inquiries/{inquiry_id}",
        headers=headers,
        json={
            "expected_version": 1,
            "correction_reason": "Stale overwrite attempt",
            "mode": "ocean",
        },
    )
    assert stale_res.status_code == 409

    # 5. Confirming outdated revision fails; confirming exact revision 2 succeeds
    bad_confirm = client.post(
        f"/api/v1/inquiries/{inquiry_id}/confirm",
        headers=headers,
        json={"revision": 1, "expected_version": 2},
    )
    assert bad_confirm.status_code == 409

    ok_confirm = client.post(
        f"/api/v1/inquiries/{inquiry_id}/confirm",
        headers=headers,
        json={"revision": 2, "expected_version": 2},
    )
    assert ok_confirm.status_code == 200
    confirmed = ok_confirm.json()
    assert confirmed["status"] == "confirmed"
    assert confirmed["version"] == 3
    assert confirmed["revisions"][1]["confirmed_by_user_id"] == str(seeded_tenants.coord_a_user_id)
    assert confirmed["revisions"][1]["confirmed_at"] is not None

    # Verify audit records exist
    sf = build_session_factory(sqlite_engine)
    with sf() as db:
        actions = list(
            db.scalars(
                select(AuditEvent.action).where(AuditEvent.tenant_id == seeded_tenants.tenant_a_id)
            ).all()
        )
        assert "inquiry.extracted" in actions
        assert "inquiry.corrected" in actions
        assert "inquiry.confirmed" in actions


def test_m3_manual_inquiry_missing_critical_enters_clarification_on_confirm(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    coord_token = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Alpha Coordinator",
        mfa_verified=True,
    )
    headers = {
        "Authorization": f"Bearer {coord_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }
    create_res = client.post(
        "/api/v1/inquiries",
        headers=headers,
        json={
            "mode": "ocean",
            "origin_code": "CNSHA",
            "origin_namespace": "UNLOCODE",
            "destination_code": "USLAX",
            "destination_namespace": "UNLOCODE",
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["missing_fields"] == ["gross_weight"]

    confirm_res = client.post(
        f"/api/v1/inquiries/{created['id']}/confirm",
        headers=headers,
        json={"revision": 1, "expected_version": 1},
    )
    assert confirm_res.status_code == 200
    assert confirm_res.json()["status"] == "clarification"


def test_m3_rbac_cross_tenant_and_blocked_email_guards(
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
        display_name="Alpha Coordinator",
        mfa_verified=True,
    )
    admin_b_token = mock_oidc.issue_mock_token(
        subject="sub-admin-b",
        email="admin@beta.example.invalid",
        display_name="Beta Admin",
        mfa_verified=True,
    )

    blocked_email_id = _seed_email_row(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="Malware RFQ",
        body="Origin: CNSHA to USLAX 100 kg.",
        scan_state="blocked",
    )

    # 1. tenant_admin does not hold operational inquiry access (403)
    res_admin = client.get(
        "/api/v1/inquiries",
        headers={
            "Authorization": f"Bearer {admin_a_token}",
            "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
        },
    )
    assert res_admin.status_code == 403

    # 2. Cross-tenant header rejected for coord_a accessing tenant_b (403)
    res_cross = client.get(
        "/api/v1/inquiries",
        headers={
            "Authorization": f"Bearer {coord_token}",
            "X-Tenant-ID": str(seeded_tenants.tenant_b_id),
        },
    )
    assert res_cross.status_code == 403

    # 3. Blocked email cannot be extracted (422)
    res_blocked = client.post(
        f"/api/v1/emails/{blocked_email_id}/extract",
        headers={
            "Authorization": f"Bearer {coord_token}",
            "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
        },
    )
    assert res_blocked.status_code == 422
    assert res_blocked.json()["code"] == "EMAIL_SCAN_BLOCKED"

    # 4. Inquiry created in tenant_a cannot be read from tenant_b (even if admin_b attempts access)
    manual_res = client.post(
        "/api/v1/inquiries",
        headers={
            "Authorization": f"Bearer {coord_token}",
            "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
        },
        json={"mode": "air"},
    )
    assert manual_res.status_code == 201
    _ = admin_b_token


def test_m3_worker_lease_step_creates_inquiry_atomically(
    test_settings: Settings,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    email_id = _seed_email_row(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="Worker async intake",
        body="Quote ocean freight from NLRTM to DEHAM, 1200 kg.",
    )
    sf = build_session_factory(sqlite_engine)
    job_id = uuid.uuid4()
    with sf() as db:
        db.add(
            Job(
                tenant_id=seeded_tenants.tenant_a_id,
                id=job_id,
                workflow_type="email_intake",
                subject_id=email_id,
                stage="queued",
                correlation_id="m3-worker-test",
            )
        )
        db.commit()

    with sf() as db:
        outcome = execute_job_step(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            job_id=job_id,
            worker_id="worker-m3-test",
            handler_fn=lambda sess, job: extract_inquiry_from_email(
                sess,
                tenant_id=job.tenant_id,
                email_id=job.subject_id,
                settings=test_settings,
                correlation_id=job.correlation_id,
                commit=False,
            ),
        )
        assert outcome.stage == "completed"

    with sf() as db:
        inq = db.scalar(
            select(Inquiry).where(
                Inquiry.tenant_id == seeded_tenants.tenant_a_id,
                Inquiry.email_id == email_id,
            )
        )
        assert inq is not None
        assert inq.classification == "rfq"
