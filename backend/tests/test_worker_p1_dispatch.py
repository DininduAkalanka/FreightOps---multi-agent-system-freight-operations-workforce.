"""FR-22 / P1 Worker Outbox Relay, Lease Fencing, DLQ Telemetry & Dispatch Tests."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.auth.mock_oidc import MockOIDCAdapter  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.database import build_session_factory  # noqa: E402
from app.core.telemetry import telemetry_registry  # noqa: E402
from app.inbox.models import Email  # noqa: E402
from app.knowledge.models import KnowledgeChunk, KnowledgeDocument  # noqa: E402
from app.main import create_app  # noqa: E402
from app.shipments.models import Shipment  # noqa: E402
from app.tracking.models import TrackingEvent  # noqa: E402
from app.workflows.models import Job, OutboxEvent  # noqa: E402
from tests.conftest import SeededTenants  # noqa: E402
from workers.tasks import (  # noqa: E402
    run_outbox_job_with_session,
    run_outbox_relay_with_session,
)


def _worker_app_settings(tmp_path: Path, **flags: bool) -> Settings:
    return Settings(
        app_env="test",
        oidc_mode="mock",
        model_gateway_mode="mock",
        allow_synthetic_seed=False,
        quarantine_storage_dir=str(tmp_path),
        enable_native_mail=flags.get("enable_native_mail", False),
        enable_carrier_tracking=flags.get("enable_carrier_tracking", False),
        enable_knowledge_rag=flags.get("enable_knowledge_rag", False),
    )


def _issue_headers(
    mock_oidc: MockOIDCAdapter,
    *,
    subject: str,
    email: str,
    display_name: str,
    tenant_id: uuid.UUID,
    mfa_verified: bool = True,
) -> dict[str, str]:
    token = mock_oidc.issue_mock_token(
        subject=subject,
        email=email,
        display_name=display_name,
        mfa_verified=mfa_verified,
    )
    return {
        "Authorization": f"Bearer {token}",
        "X-Tenant-ID": str(tenant_id),
    }


def test_worker_native_mail_sync_fail_closed_dlq_replay_and_success(
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    tmp_path: Path,
) -> None:
    telemetry_registry.reset()
    tid = seeded_tenants.tenant_a_id
    h_admin = _issue_headers(
        mock_oidc,
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Admin Alpha",
        tenant_id=tid,
    )
    h_pricing = _issue_headers(
        mock_oidc,
        subject="sub-pricing-a",
        email="pricing@alpha.example.invalid",
        display_name="Pricing Alpha",
        tenant_id=tid,
    )

    # Boot initially with native_mail enabled to authorize an active connection,
    # then test disabled worker fail-closed behavior -> DLQ -> replay -> success.
    on_cfg = _worker_app_settings(tmp_path, enable_native_mail=True)
    off_cfg = _worker_app_settings(tmp_path, enable_native_mail=False)
    on_client = TestClient(create_app(settings=on_cfg, engine=sqlite_engine))

    start_res = on_client.post(
        "/api/v1/mail-connections/start",
        headers=h_admin,
        json={
            "provider": "gmail",
            "mailbox_address": "worker-sync@alpha.example.invalid",
            "account_binding": "acct-worker-sync",
            "scopes": ["https://www.googleapis.com/auth/gmail.readonly"],
        },
    )
    assert start_res.status_code == 201
    conn_id = start_res.json()["connection_id"]
    state_val = start_res.json()["state"]

    cb_res = on_client.post(
        f"/api/v1/mail-connections/{conn_id}/callback",
        headers=h_admin,
        json={"state": state_val, "code": "synthetic-code", "account_binding": "acct-worker-sync"},
    )
    assert cb_res.status_code == 200

    # Pricing officer cannot enqueue background jobs (403).
    denied = on_client.post(
        "/api/v1/jobs",
        headers=h_pricing,
        json={"workflow_type": "native_mail_sync", "subject_id": conn_id},
    )
    assert denied.status_code == 403

    # Tenant admin enqueues native_mail_sync -> job + pending outbox row persisted.
    enq = on_client.post(
        "/api/v1/jobs",
        headers=h_admin,
        json={"workflow_type": "native_mail_sync", "subject_id": conn_id},
    )
    assert enq.status_code == 202
    job_id = uuid.UUID(enq.json()["id"])

    session_factory = build_session_factory(sqlite_engine)

    # Run with ENABLE_NATIVE_MAIL=false -> must fail closed directly into dead_letter (0 retries).
    outcome_disabled = run_outbox_job_with_session(
        session_factory,
        settings=off_cfg,
        tenant_id=tid,
        job_id=job_id,
    )
    assert outcome_disabled["stage"] == "dead_letter"
    prom_dlq = on_client.get("/metrics/prometheus")
    assert "freightops_jobs_dlq_total 1" in prom_dlq.text

    # Operator retries dead-letter job -> DLQ metric decrements back to 0.
    retried = on_client.post(f"/api/v1/jobs/{job_id}/retry", headers=h_admin)
    assert retried.status_code == 202
    assert retried.json()["stage"] == "quarantined"
    prom_requeued = on_client.get("/metrics/prometheus")
    assert "freightops_jobs_dlq_total 0" in prom_requeued.text

    # Relay pending outbox + execute with ENABLE_NATIVE_MAIL=true -> ingests mail & completes.
    dispatched: list[tuple[uuid.UUID, uuid.UUID, str]] = []
    relay_out = run_outbox_relay_with_session(
        session_factory,
        tenant_id=tid,
        dispatch_fn=lambda t_id, j_id, evt: dispatched.append((t_id, j_id, evt)),
    )
    assert int(str(relay_out["published_count"])) >= 1
    assert any(item[1] == job_id for item in dispatched)

    outcome_ok = run_outbox_job_with_session(
        session_factory,
        settings=on_cfg,
        tenant_id=tid,
        job_id=job_id,
    )
    assert outcome_ok["stage"] == "completed"
    assert outcome_ok["deduplicated"] is False

    # Re-delivery on completed job is idempotent (deduplicated=True).
    outcome_dup = run_outbox_job_with_session(
        session_factory,
        settings=on_cfg,
        tenant_id=tid,
        job_id=job_id,
    )
    assert outcome_dup["deduplicated"] is True

    with session_factory() as db:
        ingested_emails = db.scalars(select(Email).where(Email.tenant_id == tid)).all()
        assert len(ingested_emails) >= 1


def test_worker_tracking_refresh_and_knowledge_approval_guard(
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    tmp_path: Path,
) -> None:
    telemetry_registry.reset()
    tid = seeded_tenants.tenant_a_id
    h_coord = _issue_headers(
        mock_oidc,
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Coord Alpha",
        tenant_id=tid,
    )
    h_admin = _issue_headers(
        mock_oidc,
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Admin Alpha",
        tenant_id=tid,
    )

    cfg = _worker_app_settings(
        tmp_path,
        enable_carrier_tracking=True,
        enable_knowledge_rag=True,
    )
    client = TestClient(create_app(settings=cfg, engine=sqlite_engine))

    # 1. Carrier tracking worker sync.
    cust_res = client.post(
        "/api/v1/customers",
        headers=h_coord,
        json={
            "name": "Worker Ship Co",
            "external_ref": "WRK-CUST",
            "contact_email": "w@example.invalid",
        },
    )
    assert cust_res.status_code == 201
    ship_res = client.post(
        "/api/v1/shipments",
        headers=h_coord,
        json={
            "customer_id": cust_res.json()["id"],
            "external_ref": "WRK-SHP-01",
            "mode": "air",
            "origin_code": "FRA",
            "destination_code": "ORD",
        },
    )
    assert ship_res.status_code == 201
    ship_id = uuid.UUID(ship_res.json()["id"])

    trk_job = client.post(
        "/api/v1/jobs",
        headers=h_coord,
        json={"workflow_type": "tracking_refresh", "subject_id": str(ship_id)},
    )
    assert trk_job.status_code == 202
    trk_job_id = uuid.UUID(trk_job.json()["id"])

    session_factory = build_session_factory(sqlite_engine)
    trk_out = run_outbox_job_with_session(
        session_factory, settings=cfg, tenant_id=tid, job_id=trk_job_id
    )
    assert trk_out["stage"] == "completed"
    with session_factory() as db:
        events = db.scalars(
            select(TrackingEvent).where(
                TrackingEvent.tenant_id == tid, TrackingEvent.shipment_id == ship_id
            )
        ).all()
        assert len(events) >= 1

    # 2. Knowledge embedding refresh fails closed on unapproved draft SOP, succeeds post-MFA.
    sop_res = client.post(
        "/api/v1/knowledge/documents",
        headers=h_coord,
        json={
            "title": "Cold Chain Worker SOP",
            "doc_category": "sop",
            "acl_roles": ["coordinator", "reviewer"],
            "content": "[Page 1] Keep pharma cargo strictly between 2C and 8C.",
        },
    )
    assert sop_res.status_code == 201
    doc_id = uuid.UUID(sop_res.json()["id"])
    doc_ver = sop_res.json()["doc_version"]
    doc_sha = sop_res.json()["source_sha256"]

    draft_job = client.post(
        "/api/v1/jobs",
        headers=h_coord,
        json={"workflow_type": "knowledge_embedding_refresh", "subject_id": str(doc_id)},
    )
    assert draft_job.status_code == 202
    draft_job_id = uuid.UUID(draft_job.json()["id"])
    draft_out = run_outbox_job_with_session(
        session_factory, settings=cfg, tenant_id=tid, job_id=draft_job_id
    )
    assert draft_out["stage"] == "dead_letter"

    # Distinct MFA admin approves SOP -> new job completes and keeps approved status intact.
    app_res = client.post(
        f"/api/v1/knowledge/documents/{doc_id}/approve",
        headers=h_admin,
        json={"expected_doc_version": doc_ver, "expected_source_sha256": doc_sha},
    )
    assert app_res.status_code == 200
    # Damage the stored search data, so the refresh has something to repair.
    with session_factory() as db:
        chunk = db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc_id)).one()
        indexed = list(chunk.embedding)
        chunk.embedding = [0.0] * len(indexed)
        db.commit()

    ok_job = client.post(
        "/api/v1/jobs",
        headers=h_coord,
        json={"workflow_type": "knowledge_embedding_refresh", "subject_id": str(doc_id)},
    )
    assert ok_job.status_code == 202
    ok_out = run_outbox_job_with_session(
        session_factory, settings=cfg, tenant_id=tid, job_id=uuid.UUID(ok_job.json()["id"])
    )
    assert ok_out["stage"] == "completed"

    with session_factory() as db:
        refreshed_doc = db.scalar(
            select(KnowledgeDocument).where(
                KnowledgeDocument.tenant_id == tid, KnowledgeDocument.id == doc_id
            )
        )
        assert refreshed_doc is not None
        assert refreshed_doc.status == "approved"
        chunk = db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc_id)).one()
        assert list(chunk.embedding) == indexed

        # Verify unknown workflow types fail closed directly into dead_letter.
        bad_job = Job(
            tenant_id=tid,
            id=uuid.uuid4(),
            workflow_type="unsupported_payment_transfer",
            subject_id=ship_id,
            stage="queued",
            correlation_id="bad-wf-test",
        )
        db.add(bad_job)
        db.flush()
        db.add(
            OutboxEvent(
                tenant_id=tid,
                id=uuid.uuid4(),
                job_id=bad_job.id,
                event_type="workflows.unsupported.v1",
                state="published",
            )
        )
        db.commit()
        bad_job_id = bad_job.id

    bad_out = run_outbox_job_with_session(
        session_factory, settings=cfg, tenant_id=tid, job_id=bad_job_id
    )
    assert bad_out["stage"] == "dead_letter"

    # Cross-tenant isolation on /jobs/{id}: Tenant B sees 404.
    h_b = _issue_headers(
        mock_oidc,
        subject="sub-admin-b",
        email="admin@beta.example.invalid",
        display_name="Admin Beta",
        tenant_id=seeded_tenants.tenant_b_id,
    )
    assert client.get(f"/api/v1/jobs/{ok_job.json()['id']}", headers=h_b).status_code == 404

    with session_factory() as db:
        assert db.scalar(select(Shipment).where(Shipment.id == ship_id)) is not None
