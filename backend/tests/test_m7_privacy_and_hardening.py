"""TC-20, TC-30, TC-34 & TC-36: privacy export/deletion/tombstone restore, OpenAPI, kill-switch."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.audit.models import AuditEvent
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.database import build_session_factory
from app.documents.models import StoredObject
from app.inbox.models import Email
from app.inquiries.service import extract_inquiry_from_email
from app.main import create_app
from app.organizations.models import Membership, User
from app.privacy.models import DeletionTombstone
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants


def _seed_email_for_privacy(
    engine: Engine,
    *,
    tenant_id: uuid.UUID,
    subject: str,
    body: str,
) -> uuid.UUID:
    sf = build_session_factory(engine)
    obj_id = uuid.uuid4()
    email_id = uuid.uuid4()
    now = datetime.now(tz=UTC)
    with sf() as db:
        db.add(
            StoredObject(
                tenant_id=tenant_id,
                id=obj_id,
                object_key=f"tenants/{tenant_id}/privacy/{obj_id}.eml",
                sha256="f" * 64,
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
                message_id=f"m7-{email_id}@alpha.example.invalid",
                received_at=now,
                sender="pii-subject@alpha.example.invalid",
                recipient_alias="quotes@alpha.example.invalid",
                subject=subject,
                sanitized_text_preview=body,
                raw_object_id=obj_id,
                classification="rfq",
                scan_state="clean",
            )
        )
        db.commit()
    return email_id


def test_tc20_tc30_privacy_export_legal_hold_deletion_and_restore_tombstone(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    admin_mfa = mock_oidc.issue_mock_token(
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Alpha Admin",
        mfa_verified=True,
    )
    admin_no_mfa = mock_oidc.issue_mock_token(
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Alpha Admin",
        mfa_verified=False,
    )
    coord_token = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Coord",
        mfa_verified=True,
    )

    h_admin = {
        "Authorization": f"Bearer {admin_mfa}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }

    # 1. Seed email in Tenant A + another email in Tenant B
    email_a_held = _seed_email_for_privacy(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="Held RFQ",
        body="Confidential shipper data under hold",
    )
    email_a_del = _seed_email_for_privacy(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="Erasure Subject RFQ",
        body="Shipper personal contact john.doe@customer.example.invalid",
    )
    email_b = _seed_email_for_privacy(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_b_id,
        subject="Tenant B Private",
        body="Do not export to Tenant A",
    )
    _ = email_b

    # Non-admin & non-MFA rejected (403)
    assert (
        client.post(
            "/api/v1/exports",
            headers={
                "Authorization": f"Bearer {coord_token}",
                "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
            },
            json={"expires_in_days": 7},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/exports",
            headers={
                "Authorization": f"Bearer {admin_no_mfa}",
                "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
            },
            json={"expires_in_days": 7},
        ).status_code
        == 403
    )

    # 2. Tenant A export includes ONLY Tenant A records (zero Tenant B leakage)
    exp = client.post("/api/v1/exports", headers=h_admin, json={"expires_in_days": 7})
    assert exp.status_code == 201
    exp_data = exp.json()
    exported_subjects = [e["subject"] for e in exp_data["records"]["emails"]]
    assert "Held RFQ" in exported_subjects
    assert "Erasure Subject RFQ" in exported_subjects
    assert "Tenant B Private" not in exported_subjects

    # 3. Legal hold deletion request blocked from execution (409 LEGAL_HOLD_ACTIVE)
    req_held = client.post(
        "/api/v1/deletion-requests",
        headers=h_admin,
        json={
            "subject_type": "email",
            "subject_id": str(email_a_held),
            "legal_basis": "Statutory customs audit retention",
            "legal_hold": True,
            "hold_reason": "Customs inspection hold #77",
        },
    )
    assert req_held.status_code == 201
    assert req_held.json()["status"] == "blocked_legal_hold"

    exec_held = client.post(
        f"/api/v1/deletion-requests/{req_held.json()['id']}/execute",
        headers=h_admin,
        json={"expected_version": 1},
    )
    assert exec_held.status_code == 409
    assert exec_held.json()["code"] == "LEGAL_HOLD_ACTIVE"

    # 4. Deletion without hold executes cleanly and writes DeletionTombstone
    req_del = client.post(
        "/api/v1/deletion-requests",
        headers=h_admin,
        json={
            "subject_type": "email",
            "subject_id": str(email_a_del),
            "legal_basis": "Data subject erasure request",
            "legal_hold": False,
        },
    )
    assert req_del.status_code == 201
    exec_del = client.post(
        f"/api/v1/deletion-requests/{req_del.json()['id']}/execute",
        headers=h_admin,
        json={"expected_version": 1},
    )
    assert exec_del.status_code == 200
    assert exec_del.json()["status"] == "executed"

    # Verify scrubbed in DB and tombstone recorded
    sf = build_session_factory(sqlite_engine)
    with sf() as db:
        e_row = db.scalar(select(Email).where(Email.id == email_a_del))
        assert e_row is not None
        assert e_row.sanitized_text_preview == "[REDACTED_BY_DELETION_TOMBSTONE]"
        assert e_row.subject == "[REDACTED]"

        tombstones = list(
            db.scalars(
                select(DeletionTombstone).where(
                    DeletionTombstone.tenant_id == seeded_tenants.tenant_a_id
                )
            ).all()
        )
        assert len(tombstones) == 1

        # 5. Simulate backup restore resurrecting pre-deletion PII, then reconcile tombstones.
        e_row.sanitized_text_preview = "RESTORED_FROM_BACKUP_PII"
        e_row.subject = "Restored Subject"
        db.commit()

    rec = client.post("/api/v1/privacy/restore-reconcile", headers=h_admin)
    assert rec.status_code == 200
    assert rec.json() == {"tombstones_checked": 1, "records_rescrubbed": 1}

    with sf() as db:
        e_after = db.scalar(select(Email).where(Email.id == email_a_del))
        assert e_after is not None
        assert e_after.sanitized_text_preview == "[REDACTED_BY_DELETION_TOMBSTONE]"
        # Held record remained untouched!
        e_held_after = db.scalar(select(Email).where(Email.id == email_a_held))
        assert e_held_after is not None
        assert e_held_after.subject == "Held RFQ"

        actions = list(
            db.scalars(
                select(AuditEvent.action).where(AuditEvent.tenant_id == seeded_tenants.tenant_a_id)
            ).all()
        )
        assert "privacy.export_created" in actions
        assert "privacy.deletion_held" in actions
        assert "privacy.deletion_executed" in actions
        assert "privacy.tombstones_reconciled" in actions


def test_tc34_openapi_contract_matches_generated_snapshot(test_settings: Settings) -> None:
    """Ensure committed OpenAPI 3.1 contract snapshot matches live FastAPI routes cleanly."""
    repo_root = Path(__file__).resolve().parents[2]
    snapshot_path = repo_root / "docs" / "03-architecture" / "openapi.generated.json"
    assert snapshot_path.exists()
    committed = json.loads(snapshot_path.read_text(encoding="utf-8"))

    app = create_app(settings=test_settings)
    live = app.openapi()
    assert live == committed

    paths = set(live["paths"].keys())
    for required in (
        "/healthz",
        "/api/v1/me",
        "/api/v1/emails/{email_id}/extract",
        "/api/v1/inquiries/{inquiry_id}/confirm",
        "/api/v1/rate-imports",
        "/api/v1/rate-versions/{rate_version_id}/publish",
        "/api/v1/quotes",
        "/api/v1/approvals/{approval_id}/decision",
        "/api/v1/quotes/{quote_id}/export",
        "/api/v1/customers",
        "/api/v1/shipments/{shipment_id}",
        "/api/v1/exceptions/{exception_id}/resolve",
        "/api/v1/usage",
        "/api/v1/metrics",
        "/api/v1/exports",
        "/api/v1/deletion-requests/{request_id}/execute",
    ):
        assert required in paths


def test_tc36_global_kill_switch_preserves_full_manual_vertical_slice(
    tmp_path: Path,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    """Verify full manual P0 workflow succeeds even with global AI kill-switch enabled."""
    kill_settings = Settings(
        app_env="test",
        oidc_mode="mock",
        model_gateway_mode="disabled",
        ai_kill_switch_enabled=True,
        allow_synthetic_seed=False,
        database_url="sqlite+pysqlite:///:memory:",
        quarantine_storage_dir=str(tmp_path / "q"),
    )
    app = create_app(settings=kill_settings, engine=sqlite_engine)
    client = TestClient(app)
    oidc = MockOIDCAdapter(kill_settings)

    sf = build_session_factory(sqlite_engine)
    rev_id = uuid.uuid4()
    with sf() as db:
        db.add(
            User(
                id=rev_id,
                issuer=kill_settings.oidc_issuer_url,
                subject="sub-tc36-rev",
                email="tc36-rev@alpha.example.invalid",
                display_name="Reviewer",
            )
        )
        db.flush()
        db.add(
            Membership(
                tenant_id=seeded_tenants.tenant_a_id,
                id=uuid.uuid4(),
                user_id=rev_id,
                role="reviewer",
                status="active",
            )
        )
        db.commit()

    email_id = _seed_email_for_privacy(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="Kill-switch RFQ",
        body="Manual operator entry during provider outage.",
    )
    with sf() as db:
        detail = extract_inquiry_from_email(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            email_id=email_id,
            settings=kill_settings,
        )
        assert detail.status == "needs_review"
        assert "AI_KILL_SWITCH_ENABLED" in detail.warnings

    coord_token = oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Coord",
        mfa_verified=True,
    )
    h_coord = {
        "Authorization": f"Bearer {coord_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }

    # Operator completes inquiry manually despite kill switch
    patched = client.patch(
        f"/api/v1/inquiries/{detail.id}",
        headers={**h_coord, "If-Match": "1"},
        json={
            "correction_reason": "Entered manually during AI outage",
            "mode": "ocean",
            "origin_namespace": "UNLOCODE",
            "origin_code": "CNSHA",
            "destination_namespace": "UNLOCODE",
            "destination_code": "USLAX",
            "gross_weight": "500",
            "weight_unit": "kg",
        },
    )
    assert patched.status_code == 200
    conf = client.post(
        f"/api/v1/inquiries/{detail.id}/confirm",
        headers=h_coord,
        json={"revision": 2, "expected_version": 2},
    )
    assert conf.status_code == 200
    assert conf.json()["status"] == "confirmed"
