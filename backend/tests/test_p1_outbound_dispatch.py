"""FR-26 / TC-25 / SEC-08 / NFR-10: Flag-gated outbound dispatch & UNKNOWN_EFFECT freeze."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from app.approvals.models import Approval
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.database import build_session_factory
from app.integrations.outbound import (
    MockOutboundDispatchAdapter,
    OutboundDispatchRequest,
    WebhookOutboundDispatchAdapter,
)
from app.main import create_app
from app.organizations.models import Membership, User
from app.quotations.models import QuoteRevision
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants
from tests.test_m5_approvals_and_export import _bootstrap_firm_quote


def _outbound_app_and_client(
    sqlite_engine: Engine,
    tmp_path: object,
    *,
    enable_outbound_send: bool = True,
    dispatcher: MockOutboundDispatchAdapter | None = None,
) -> tuple[Any, TestClient]:
    cfg = Settings(
        app_env="test",
        oidc_mode="mock",
        model_gateway_mode="mock",
        allow_synthetic_seed=False,
        enable_outbound_send=enable_outbound_send,
        outbound_provider_mode="mock",
        database_url="sqlite+pysqlite:///:memory:",
        quarantine_storage_dir=str(tmp_path),
    )
    app = create_app(settings=cfg, engine=sqlite_engine)
    if dispatcher is not None:
        app.state.outbound_dispatcher = dispatcher
    return app, TestClient(app)


def _approve_quote(
    client: TestClient,
    quote_data: dict[str, str],
    tid: str,
) -> dict[str, Any]:
    h_mgr = {"Authorization": f"Bearer {quote_data['mgr_token']}", "X-Tenant-ID": tid}
    h_rev = {"Authorization": f"Bearer {quote_data['rev_token']}", "X-Tenant-ID": tid}

    sub = client.post(
        f"/api/v1/quotes/{quote_data['quote_id']}/submit",
        headers=h_mgr,
        json={
            "revision": 1,
            "expected_version": 1,
            "expected_payload_hash": quote_data["payload_hash"],
        },
    )
    assert sub.status_code == 201
    approval_id = sub.json()["id"]

    dec = client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        headers=h_rev,
        json={
            "decision": "approved",
            "reason": "Verified rate & margin for FR-26 outbound test",
            "expected_payload_hash": quote_data["payload_hash"],
            "expected_version": 1,
        },
    )
    assert dec.status_code == 200
    return dict(dec.json())


def test_tc25_outbound_happy_path_idempotency_and_tampered_hash_blocked(
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    tmp_path: object,
) -> None:
    dispatcher = MockOutboundDispatchAdapter(forced_outcome="SENT")
    _, client = _outbound_app_and_client(
        sqlite_engine,
        tmp_path,
        enable_outbound_send=True,
        dispatcher=dispatcher,
    )
    caps = client.get("/api/v1/system/capabilities").json()
    assert caps["phase"] == "P1-OUTBOUND"
    assert caps["p1_capabilities"]["outbound_send"] is True
    assert caps["deferred_features"]["outbound_send"] is True

    test_settings = Settings(app_env="test", enable_outbound_send=True)
    ctx_data = _bootstrap_firm_quote(
        client, test_settings, mock_oidc, sqlite_engine, seeded_tenants
    )
    tid = str(seeded_tenants.tenant_a_id)
    h_mgr = {"Authorization": f"Bearer {ctx_data['mgr_token']}", "X-Tenant-ID": tid}

    _approve_quote(client, ctx_data, tid)

    # 1. Wrong expected_payload_hash denied BEFORE calling provider.
    bad_hash_res = client.post(
        f"/api/v1/quotes/{ctx_data['quote_id']}/send",
        headers={**h_mgr, "Idempotency-Key": "send-bad-hash"},
        json={
            "recipient_email": "buyer@shipper.example.invalid",
            "expected_payload_hash": "f" * 64,
            "channel": "email_mock",
        },
    )
    assert bad_hash_res.status_code == 409
    assert bad_hash_res.json()["code"] == "PAYLOAD_HASH_MISMATCH"
    assert len(dispatcher.calls) == 0

    # 2. Tampering approval.payload_hash in DB blocks send cleanly (TC-25).
    session_factory = build_session_factory(sqlite_engine)
    with session_factory() as db:
        app_row = db.scalar(
            select(Approval).where(Approval.quote_id == uuid.UUID(ctx_data["quote_id"]))
        )
        assert app_row is not None
        orig_hash = app_row.payload_hash
        app_row.payload_hash = "e" * 64
        db.commit()

    tamper_res = client.post(
        f"/api/v1/quotes/{ctx_data['quote_id']}/send",
        headers={**h_mgr, "Idempotency-Key": "send-tampered-approval"},
        json={
            "recipient_email": "buyer@shipper.example.invalid",
            "expected_payload_hash": ctx_data["payload_hash"],
            "channel": "email_mock",
        },
    )
    assert tamper_res.status_code == 409
    assert tamper_res.json()["code"] == "PAYLOAD_HASH_MISMATCH"
    assert len(dispatcher.calls) == 0

    # Restore valid approval hash for happy-path send.
    with session_factory() as db:
        app_row = db.scalar(
            select(Approval).where(Approval.quote_id == uuid.UUID(ctx_data["quote_id"]))
        )
        assert app_row is not None
        app_row.payload_hash = orig_hash
        db.commit()

    # 3. Valid hash-bound dispatch succeeds once; same Idempotency-Key replays without double-send.
    send_res = client.post(
        f"/api/v1/quotes/{ctx_data['quote_id']}/send",
        headers={**h_mgr, "Idempotency-Key": "send-rev1-key"},
        json={
            "recipient_email": "buyer@shipper.example.invalid",
            "expected_payload_hash": ctx_data["payload_hash"],
            "channel": "email_mock",
        },
    )
    assert send_res.status_code == 201
    sent_body = send_res.json()
    assert sent_body["state"] == "sent"
    assert sent_body["provider_event_id"].startswith("mock-msg-")
    assert len(dispatcher.calls) == 1

    replay_res = client.post(
        f"/api/v1/quotes/{ctx_data['quote_id']}/send",
        headers={**h_mgr, "Idempotency-Key": "send-rev1-key"},
        json={
            "recipient_email": "buyer@shipper.example.invalid",
            "expected_payload_hash": ctx_data["payload_hash"],
            "channel": "email_mock",
        },
    )
    assert replay_res.status_code == 201
    assert replay_res.json()["id"] == sent_body["id"]
    assert len(dispatcher.calls) == 1

    # Different idempotency key for same revision & recipient blocked cleanly (no duplicate send).
    dup_res = client.post(
        f"/api/v1/quotes/{ctx_data['quote_id']}/send",
        headers={**h_mgr, "Idempotency-Key": "send-rev1-duplicate"},
        json={
            "recipient_email": "buyer@shipper.example.invalid",
            "expected_payload_hash": ctx_data["payload_hash"],
            "channel": "email_mock",
        },
    )
    assert dup_res.status_code == 409
    assert dup_res.json()["code"] == "OUTBOUND_ALREADY_SENT"
    assert len(dispatcher.calls) == 1


def test_tc25_unknown_effect_freezes_retries_and_requires_mfa_reconciliation(
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    tmp_path: object,
) -> None:
    dispatcher = MockOutboundDispatchAdapter(forced_outcome="UNKNOWN_EFFECT")
    app, client = _outbound_app_and_client(
        sqlite_engine,
        tmp_path,
        enable_outbound_send=True,
        dispatcher=dispatcher,
    )
    test_settings = Settings(app_env="test", enable_outbound_send=True)
    ctx_data = _bootstrap_firm_quote(
        client, test_settings, mock_oidc, sqlite_engine, seeded_tenants
    )
    tid = str(seeded_tenants.tenant_a_id)
    h_mgr = {"Authorization": f"Bearer {ctx_data['mgr_token']}", "X-Tenant-ID": tid}
    h_rev = {"Authorization": f"Bearer {ctx_data['rev_token']}", "X-Tenant-ID": tid}

    _approve_quote(client, ctx_data, tid)

    # 1. Timeout returns 504 OUTBOUND_UNKNOWN_EFFECT and commits frozen effect record.
    timeout_res = client.post(
        f"/api/v1/quotes/{ctx_data['quote_id']}/send",
        headers={**h_mgr, "Idempotency-Key": "send-timeout-1"},
        json={
            "recipient_email": "customer@shipper.example.invalid",
            "expected_payload_hash": ctx_data["payload_hash"],
            "channel": "email_mock",
        },
    )
    assert timeout_res.status_code == 504
    assert timeout_res.json()["code"] == "OUTBOUND_UNKNOWN_EFFECT"
    assert len(dispatcher.calls) == 1

    # 2. Subsequent retry (even with new Idempotency-Key) -> 409 UNKNOWN_EFFECT_FROZEN
    retry_res = client.post(
        f"/api/v1/quotes/{ctx_data['quote_id']}/send",
        headers={**h_mgr, "Idempotency-Key": "send-timeout-retry-2"},
        json={
            "recipient_email": "customer@shipper.example.invalid",
            "expected_payload_hash": ctx_data["payload_hash"],
            "channel": "email_mock",
        },
    )
    assert retry_res.status_code == 409
    assert retry_res.json()["code"] == "UNKNOWN_EFFECT_FROZEN"
    assert len(dispatcher.calls) == 1

    effects_res = client.get(
        f"/api/v1/quotes/{ctx_data['quote_id']}/outbound-effects",
        headers=h_mgr,
    )
    assert effects_res.status_code == 200
    effect = effects_res.json()["items"][0]
    assert effect["state"] == "unknown_effect_frozen"

    # Coordinator (role disallowed) & non-MFA reviewer cannot reconcile -> 403.
    h_coord = {"Authorization": f"Bearer {ctx_data['coord_token']}", "X-Tenant-ID": tid}
    h_rev_nomfa = {"Authorization": f"Bearer {ctx_data['rev_no_mfa_token']}", "X-Tenant-ID": tid}
    coord_rec = client.post(
        f"/api/v1/outbound-effects/{effect['id']}/reconcile",
        headers=h_coord,
        json={
            "outcome": "confirmed_not_sent",
            "reason": "Checked SMTP relay logs; payload never arrived",
            "expected_version": effect["version"],
        },
    )
    assert coord_rec.status_code == 403

    nomfa_rec = client.post(
        f"/api/v1/outbound-effects/{effect['id']}/reconcile",
        headers=h_rev_nomfa,
        json={
            "outcome": "confirmed_not_sent",
            "reason": "Missing MFA check",
            "expected_version": effect["version"],
        },
    )
    assert nomfa_rec.status_code == 403

    # Tenant B admin cannot access Tenant A effect -> 404.
    admin_b_tok = mock_oidc.issue_mock_token(
        subject="sub-admin-b",
        email="admin@beta.example.invalid",
        display_name="Beta Admin",
        mfa_verified=True,
    )
    cross_rec = client.post(
        f"/api/v1/outbound-effects/{effect['id']}/reconcile",
        headers={
            "Authorization": f"Bearer {admin_b_tok}",
            "X-Tenant-ID": str(seeded_tenants.tenant_b_id),
        },
        json={
            "outcome": "confirmed_not_sent",
            "reason": "Cross tenant probe",
            "expected_version": effect["version"],
        },
    )
    assert cross_rec.status_code == 404

    # MFA reviewer confirms provider never received it -> void, allowing a safe fresh attempt.
    ok_rec = client.post(
        f"/api/v1/outbound-effects/{effect['id']}/reconcile",
        headers=h_rev,
        json={
            "outcome": "confirmed_not_sent",
            "reason": "Verified provider queue empty; safe to resend",
            "expected_version": effect["version"],
        },
    )
    assert ok_rec.status_code == 200
    assert ok_rec.json()["state"] == "reconciled_void"

    # Now switch mock dispatcher to healthy SENT and dispatch cleanly with fresh Idempotency-Key.
    app.state.outbound_dispatcher.forced_outcome = "SENT"
    resend_res = client.post(
        f"/api/v1/quotes/{ctx_data['quote_id']}/send",
        headers={**h_mgr, "Idempotency-Key": "send-after-void-reconcile"},
        json={
            "recipient_email": "customer@shipper.example.invalid",
            "expected_payload_hash": ctx_data["payload_hash"],
            "channel": "email_mock",
        },
    )
    assert resend_res.status_code == 201
    assert resend_res.json()["state"] == "sent"
    assert len(dispatcher.calls) == 2


def test_tc25_revoked_approver_and_expired_quote_block_send(
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    tmp_path: object,
) -> None:
    dispatcher = MockOutboundDispatchAdapter(forced_outcome="SENT")
    _, client = _outbound_app_and_client(
        sqlite_engine,
        tmp_path,
        enable_outbound_send=True,
        dispatcher=dispatcher,
    )
    test_settings = Settings(app_env="test", enable_outbound_send=True)
    ctx_data = _bootstrap_firm_quote(
        client, test_settings, mock_oidc, sqlite_engine, seeded_tenants
    )
    tid = str(seeded_tenants.tenant_a_id)
    h_mgr = {"Authorization": f"Bearer {ctx_data['mgr_token']}", "X-Tenant-ID": tid}
    approval = _approve_quote(client, ctx_data, tid)

    session_factory = build_session_factory(sqlite_engine)
    with session_factory() as db:
        rev_user = db.scalar(select(User).where(User.id == uuid.UUID(approval["reviewer_id"])))
        assert rev_user is not None
        rev_mem = db.scalar(
            select(Membership).where(
                Membership.tenant_id == seeded_tenants.tenant_a_id,
                Membership.user_id == rev_user.id,
            )
        )
        assert rev_mem is not None
        rev_mem.status = "revoked"
        db.commit()

    revoked_res = client.post(
        f"/api/v1/quotes/{ctx_data['quote_id']}/send",
        headers={**h_mgr, "Idempotency-Key": "send-revoked-reviewer"},
        json={
            "recipient_email": "buyer@shipper.example.invalid",
            "expected_payload_hash": ctx_data["payload_hash"],
        },
    )
    assert revoked_res.status_code == 403
    assert revoked_res.json()["code"] == "APPROVER_MEMBERSHIP_REVOKED"
    assert len(dispatcher.calls) == 0

    with session_factory() as db:
        rev_mem = db.scalar(
            select(Membership).where(
                Membership.tenant_id == seeded_tenants.tenant_a_id,
                Membership.user_id == uuid.UUID(approval["reviewer_id"]),
            )
        )
        assert rev_mem is not None
        rev_mem.status = "active"
        q_rev = db.scalar(
            select(QuoteRevision).where(QuoteRevision.quote_id == uuid.UUID(ctx_data["quote_id"]))
        )
        assert q_rev is not None
        q_rev.expires_at = datetime.now(tz=UTC) - timedelta(hours=1)
        db.commit()

    expired_res = client.post(
        f"/api/v1/quotes/{ctx_data['quote_id']}/send",
        headers={**h_mgr, "Idempotency-Key": "send-expired-quote"},
        json={
            "recipient_email": "buyer@shipper.example.invalid",
            "expected_payload_hash": ctx_data["payload_hash"],
        },
    )
    assert expired_res.status_code == 422
    assert expired_res.json()["code"] == "APPROVAL_EXPIRED"
    assert len(dispatcher.calls) == 0


def test_webhook_outbound_adapter_ssrf_hmac_and_timeout_mapping() -> None:
    with pytest.raises(ValueError):
        WebhookOutboundDispatchAdapter(
            Settings(
                app_env="test",
                enable_outbound_send=True,
                outbound_provider_mode="webhook",
                outbound_webhook_url="https://169.254.169.254/latest/meta-data",
                outbound_allowed_hosts=["169.254.169.254"],
            )
        )

    captured_sig = ""

    def _handler_ok(request: httpx.Request) -> httpx.Response:
        nonlocal captured_sig
        captured_sig = request.headers.get("X-FreightOps-Signature", "")
        return httpx.Response(200, json={"provider_event_id": "wh-evt-123"})

    cfg = Settings(
        app_env="test",
        enable_outbound_send=True,
        outbound_provider_mode="webhook",
        outbound_webhook_url="https://hooks.partner.example.invalid/dispatch",
        outbound_allowed_hosts=["hooks.partner.example.invalid"],
        webhook_signing_secret=SecretStr("synthetic-outbound-secret-0123456789abcdef"),
    )
    ok_adapter = WebhookOutboundDispatchAdapter(
        cfg,
        client=httpx.Client(transport=httpx.MockTransport(_handler_ok)),
    )
    req = OutboundDispatchRequest(
        tenant_id=uuid.uuid4(),
        correlation_id="trace-1",
        effect_id=uuid.uuid4(),
        idempotency_key="idem-1",
        quote_id=uuid.uuid4(),
        revision=1,
        payload_hash="a" * 64,
        effect_hash="b" * 64,
        recipient_email="buyer@shipper.example.invalid",
        channel="webhook",
        subject="FreightOps Quote",
        body_text="Approved quote body",
        timeout_seconds=5.0,
    )
    res_ok = ok_adapter.dispatch(req)
    assert res_ok.outcome == "SENT"
    assert res_ok.provider_event_id == "wh-evt-123"
    assert captured_sig.startswith("sha256=")

    def _handler_timeout(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout")

    timeout_adapter = WebhookOutboundDispatchAdapter(
        cfg,
        client=httpx.Client(transport=httpx.MockTransport(_handler_timeout)),
    )
    res_to = timeout_adapter.dispatch(req)
    assert res_to.outcome == "UNKNOWN_EFFECT"
    assert res_to.error_code == "TIMEOUT_UNKNOWN_EFFECT"
