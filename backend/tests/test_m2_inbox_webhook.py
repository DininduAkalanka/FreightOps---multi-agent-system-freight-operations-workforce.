"""TC-04 & TC-35: Signed email webhook auth, dedupe, alias binding, and XSS scrubbing."""

from __future__ import annotations

import base64
import time
import uuid

from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.database import build_session_factory
from app.inbox.service import sign_webhook_body
from app.workflows.models import Job
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants


def _register_alias(
    client: TestClient,
    *,
    admin_token: str,
    tenant_id: uuid.UUID,
    alias: str,
    account_id: str,
) -> None:
    res = client.post(
        "/api/v1/inbound-aliases",
        headers={
            "Authorization": f"Bearer {admin_token}",
            "X-Tenant-ID": str(tenant_id),
        },
        json={
            "alias_address": alias,
            "provider": "mock_forwarding",
            "provider_account_binding": account_id,
        },
    )
    assert res.status_code == 201


def test_tc04_webhook_signature_replay_and_unbound_alias_rejected(
    client: TestClient,
    test_settings: Settings,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    admin_a = mock_oidc.issue_mock_token(
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Alpha Admin",
        mfa_verified=True,
    )
    _register_alias(
        client,
        admin_token=admin_a,
        tenant_id=seeded_tenants.tenant_a_id,
        alias="rfq@alpha.example.invalid",
        account_id="acct-alpha",
    )

    payload: dict[str, object] = {
        "provider_event_id": "evt-001",
        "account_id": "acct-alpha",
        "message_id": "<msg-001@shipper.example.invalid>",
        "recipient_alias": "rfq@alpha.example.invalid",
        "sender": "buyer@shipper.example.invalid",
        "subject": "RFQ Colombo to London 350 kg",
        "received_at": "2026-12-03T10:00:00Z",
        "text_body": "Please quote 20 cartons 350 kg CMB to LHR.",
        "html_body": "",
        "attachments": [],
    }
    secret = test_settings.webhook_signing_secret.get_secret_value()
    now_ts = int(time.time())
    raw, sig = sign_webhook_body(payload, timestamp=now_ts, secret=secret)

    # Forged signature -> 401
    forged = client.post(
        "/api/v1/webhooks/email/mock_forwarding",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Webhook-Timestamp": str(now_ts),
            "X-Webhook-Signature": "sha256=deadbeef",
        },
    )
    assert forged.status_code == 401

    # Expired timestamp -> 401
    old_ts = now_ts - 600
    old_raw, old_sig = sign_webhook_body(payload, timestamp=old_ts, secret=secret)
    expired = client.post(
        "/api/v1/webhooks/email/mock_forwarding",
        content=old_raw,
        headers={
            "Content-Type": "application/json",
            "X-Webhook-Timestamp": str(old_ts),
            "X-Webhook-Signature": old_sig,
        },
    )
    assert expired.status_code == 401
    assert expired.json()["code"] == "WEBHOOK_TIMESTAMP_EXPIRED"

    # Unbound alias -> 403 without tenant disclosure
    unbound_payload = {**payload, "recipient_alias": "unknown@other.example.invalid"}
    u_raw, u_sig = sign_webhook_body(unbound_payload, timestamp=now_ts, secret=secret)
    unbound = client.post(
        "/api/v1/webhooks/email/mock_forwarding",
        content=u_raw,
        headers={
            "Content-Type": "application/json",
            "X-Webhook-Timestamp": str(now_ts),
            "X-Webhook-Signature": u_sig,
        },
    )
    assert unbound.status_code == 403
    assert unbound.json()["code"] == "WEBHOOK_ALIAS_REJECTED"


def test_tc04_duplicate_webhook_event_persists_once_and_scrubs_xss(
    client: TestClient,
    test_settings: Settings,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    sqlite_engine: Engine,
) -> None:
    admin_a = mock_oidc.issue_mock_token(
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Alpha Admin",
        mfa_verified=True,
    )
    coord_a = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Alpha Coordinator",
        mfa_verified=False,
    )
    _register_alias(
        client,
        admin_token=admin_a,
        tenant_id=seeded_tenants.tenant_a_id,
        alias="intake@alpha.example.invalid",
        account_id="acct-alpha",
    )

    valid_pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF"
    payload: dict[str, object] = {
        "provider_event_id": "evt-dup-100",
        "account_id": "acct-alpha",
        "message_id": "<msg-dup@shipper.example.invalid>",
        "recipient_alias": "intake@alpha.example.invalid",
        "sender": "buyer@shipper.example.invalid",
        "subject": "Air RFQ CMB-LHR",
        "received_at": "2026-12-03T10:05:00Z",
        "text_body": "",
        "html_body": (
            "<div><script>alert('xss')</script>"
            "<img src='https://tracker.invalid/pixel.png'/>"
            "<p>350 kg garments CMB to LHR</p></div>"
        ),
        "attachments": [
            {
                "filename": "packing.pdf",
                "declared_mime": "application/pdf",
                "content_base64": base64.b64encode(valid_pdf).decode("ascii"),
            }
        ],
    }
    secret = test_settings.webhook_signing_secret.get_secret_value()
    now_ts = int(time.time())
    raw, sig = sign_webhook_body(payload, timestamp=now_ts, secret=secret)
    headers = {
        "Content-Type": "application/json",
        "X-Webhook-Timestamp": str(now_ts),
        "X-Webhook-Signature": sig,
    }

    first = client.post("/api/v1/webhooks/email/mock_forwarding", content=raw, headers=headers)
    assert first.status_code == 202
    assert first.json()["deduplicated"] is False
    email_id = first.json()["email_id"]
    job_id = first.json()["job_id"]

    # Second identical delivery -> returns exact same email_id and job_id without duplicate job!
    second = client.post("/api/v1/webhooks/email/mock_forwarding", content=raw, headers=headers)
    assert second.status_code == 202
    assert second.json()["deduplicated"] is True
    assert second.json()["email_id"] == email_id
    assert second.json()["job_id"] == job_id

    session_factory = build_session_factory(sqlite_engine)
    with session_factory() as db:
        job_count = db.scalar(select(func.count()).select_from(Job))
        assert job_count == 1

    # Verify HTML/XSS and tracking URLs are scrubbed in inbox detail (TC-35).
    detail = client.get(
        f"/api/v1/emails/{email_id}",
        headers={
            "Authorization": f"Bearer {coord_a}",
            "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
        },
    )
    assert detail.status_code == 200
    preview = detail.json()["sanitized_text_preview"]
    assert "<script>" not in preview
    assert "alert(" not in preview
    assert "tracker.invalid" not in preview
    assert "350 kg garments CMB to LHR" in preview
    assert detail.json()["attachments"][0]["parse_status"] == "ready_for_extraction"

    # List inbox with coordinator role + verify Tenant B gets 404 on Tenant A email ID.
    listed = client.get(
        "/api/v1/emails",
        headers={
            "Authorization": f"Bearer {coord_a}",
            "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
        },
    )
    assert listed.status_code == 200
    assert len(listed.json()["items"]) == 1

    admin_b = mock_oidc.issue_mock_token(
        subject="sub-admin-b",
        email="admin@beta.example.invalid",
        display_name="Beta Admin",
        mfa_verified=True,
    )
    # Verify Tenant B admin cannot read Tenant A's inbox email.
    cross_tenant = client.get(
        f"/api/v1/emails/{email_id}",
        headers={
            "Authorization": f"Bearer {admin_b}",
            "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
        },
    )
    assert cross_tenant.status_code == 403
