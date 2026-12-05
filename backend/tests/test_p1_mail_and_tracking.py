"""FR-24 / FR-25 / TC-23 / TC-24 / SEC-07: Native OAuth mail & carrier tracking tests."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from app.audit.models import AuditEvent
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.database import build_session_factory
from app.integrations.native_mail import FetchedNativeEmail, MockNativeMailAdapter
from app.integrations.tracking import MockCarrierTrackingAdapter, ObservedTrackingEvent
from app.main import create_app
from app.native_mail.models import MailOAuthConnection
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants


def _p1_client(
    sqlite_engine: Engine,
    tmp_path: object,
    *,
    enable_native_mail: bool = True,
    enable_carrier_tracking: bool = True,
    mail_adapter: MockNativeMailAdapter | None = None,
    tracking_adapter: MockCarrierTrackingAdapter | None = None,
) -> tuple[Any, TestClient]:
    cfg = Settings(
        app_env="test",
        oidc_mode="mock",
        model_gateway_mode="mock",
        allow_synthetic_seed=False,
        enable_native_mail=enable_native_mail,
        enable_carrier_tracking=enable_carrier_tracking,
        database_url="sqlite+pysqlite:///:memory:",
        quarantine_storage_dir=str(tmp_path),
    )
    app = create_app(settings=cfg, engine=sqlite_engine)
    if mail_adapter is not None:
        app.state.native_mail_adapter = mail_adapter
    if tracking_adapter is not None:
        app.state.carrier_tracking_adapter = tracking_adapter
    return app, TestClient(app)


def test_mail_and_tracking_fail_closed_when_disabled(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    admin_tok = mock_oidc.issue_mock_token(
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Alpha Admin",
        mfa_verified=True,
    )
    headers = {
        "Authorization": f"Bearer {admin_tok}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }

    mail_res = client.post(
        "/api/v1/mail-connections/start",
        headers=headers,
        json={
            "provider": "gmail",
            "mailbox_address": "ops@alpha.example.invalid",
            "account_binding": "acct-1",
            "scopes": ["https://www.googleapis.com/auth/gmail.readonly"],
        },
    )
    assert mail_res.status_code == 503
    assert mail_res.json()["code"] == "FEATURE_DISABLED"

    coord_tok = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Alpha Coordinator",
        mfa_verified=False,
    )
    coord_headers = {
        "Authorization": f"Bearer {coord_tok}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }
    trk_res = client.get(
        f"/api/v1/shipments/{uuid.uuid4()}/tracking",
        headers=coord_headers,
    )
    assert trk_res.status_code == 503
    assert trk_res.json()["code"] == "FEATURE_DISABLED"


def test_tc23_oauth_scope_state_encryption_revocation_and_zero_token_logs(
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    tmp_path: object,
) -> None:
    mail_adapter = MockNativeMailAdapter()
    _, client = _p1_client(
        sqlite_engine,
        tmp_path,
        enable_native_mail=True,
        enable_carrier_tracking=False,
        mail_adapter=mail_adapter,
    )
    admin_a_tok = mock_oidc.issue_mock_token(
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Alpha Admin",
        mfa_verified=True,
    )
    admin_b_tok = mock_oidc.issue_mock_token(
        subject="sub-admin-b",
        email="admin@beta.example.invalid",
        display_name="Beta Admin",
        mfa_verified=True,
    )
    h_a = {"Authorization": f"Bearer {admin_a_tok}", "X-Tenant-ID": str(seeded_tenants.tenant_a_id)}
    h_b = {"Authorization": f"Bearer {admin_b_tok}", "X-Tenant-ID": str(seeded_tenants.tenant_b_id)}

    # 1. Over-broad write/send scopes blocked cleanly -> 422 INVALID_OAUTH_SCOPE.
    bad_scope = client.post(
        "/api/v1/mail-connections/start",
        headers=h_a,
        json={
            "provider": "gmail",
            "mailbox_address": "ops@alpha.example.invalid",
            "account_binding": "acct-alpha",
            "scopes": ["https://mail.google.com/"],
        },
    )
    assert bad_scope.status_code == 422
    assert bad_scope.json()["code"] == "INVALID_OAUTH_SCOPE"

    # 2. Valid least-privilege OAuth consent start.
    start_res = client.post(
        "/api/v1/mail-connections/start",
        headers=h_a,
        json={
            "provider": "gmail",
            "mailbox_address": "ops@alpha.example.invalid",
            "account_binding": "acct-alpha",
            "scopes": ["https://www.googleapis.com/auth/gmail.readonly"],
        },
    )
    assert start_res.status_code == 201
    start_body = start_res.json()
    conn_id = start_body["connection_id"]
    state = start_body["state"]

    # 3. Invalid state & cross-account callback attempts rejected cleanly.
    bad_state = client.post(
        f"/api/v1/mail-connections/{conn_id}/callback",
        headers=h_a,
        json={"state": "tampered-state-123", "code": "code-1", "account_binding": "acct-alpha"},
    )
    assert bad_state.status_code == 409
    assert bad_state.json()["code"] == "OAUTH_STATE_MISMATCH"

    cross_acct = client.post(
        f"/api/v1/mail-connections/{conn_id}/callback",
        headers=h_a,
        json={"state": state, "code": "code-1", "account_binding": "acct-other-tenant"},
    )
    assert cross_acct.status_code == 409
    assert cross_acct.json()["code"] == "CROSS_ACCOUNT_MISMATCH"

    # 4. Valid state + matching account completes callback & encrypts token ref.
    cb_res = client.post(
        f"/api/v1/mail-connections/{conn_id}/callback",
        headers=h_a,
        json={"state": state, "code": "consent-code-1", "account_binding": "acct-alpha"},
    )
    assert cb_res.status_code == 200
    assert cb_res.json()["status"] == "active"
    assert cb_res.json()["has_encrypted_token"] is True
    assert "mock-access-" not in cb_res.text
    assert "mock-refresh-" not in cb_res.text

    session_factory = build_session_factory(sqlite_engine)
    with session_factory() as db:
        row = db.scalar(
            select(MailOAuthConnection).where(MailOAuthConnection.id == uuid.UUID(conn_id))
        )
        assert row is not None
        assert row.encrypted_token_ref is not None
        assert "mock-access-" not in row.encrypted_token_ref
        assert "mock-refresh-" not in row.encrypted_token_ref
        audits = list(db.scalars(select(AuditEvent)).all())
        for ev in audits:
            assert "mock-access-" not in str(ev.redacted_delta)
            assert "mock-refresh-" not in str(ev.redacted_delta)

    # 5. Sync fetches messages & deduplicates cleanly; cross-tenant denied.
    mail_adapter.synthetic_messages = [
        FetchedNativeEmail(
            provider_event_id="gmail-msg-001",
            message_id="<gmail-msg-001@shipper.example.invalid>",
            received_at=datetime.now(tz=UTC),
            sender="shipper@client.example.invalid",
            recipient="ops@alpha.example.invalid",
            subject="Air RFQ FRA -> JFK 250 kg",
            body_text="Air quote request 250 kg <script>alert(1)</script> FRA to JFK.",
        )
    ]
    sync1 = client.post(f"/api/v1/mail-connections/{conn_id}/sync", headers=h_a)
    assert sync1.status_code == 200
    assert sync1.json()["ingested_count"] == 1

    sync2 = client.post(f"/api/v1/mail-connections/{conn_id}/sync", headers=h_a)
    assert sync2.status_code == 200
    assert sync2.json()["deduplicated_count"] == 1

    cross_sync = client.post(f"/api/v1/mail-connections/{conn_id}/sync", headers=h_b)
    assert cross_sync.status_code == 404

    # 6. Manual revoke clears token and halts all subsequent calls.
    calls_before_revoke = mail_adapter.fetch_calls
    rev_res = client.post(
        f"/api/v1/mail-connections/{conn_id}/revoke",
        headers=h_a,
        json={"reason": "Rotating credentials"},
    )
    assert rev_res.status_code == 200
    assert rev_res.json()["status"] == "revoked"
    assert rev_res.json()["has_encrypted_token"] is False

    blocked_sync = client.post(f"/api/v1/mail-connections/{conn_id}/sync", headers=h_a)
    assert blocked_sync.status_code == 403
    assert blocked_sync.json()["code"] == "CONNECTION_REVOKED"
    assert mail_adapter.fetch_calls == calls_before_revoke

    # 7. Provider-side AUTH_REVOKED disables second connection automatically.
    s2 = client.post(
        "/api/v1/mail-connections/start",
        headers=h_a,
        json={
            "provider": "ms_graph",
            "mailbox_address": "graph@alpha.example.invalid",
            "account_binding": "acct-graph",
            "scopes": ["Mail.Read", "offline_access"],
        },
    ).json()
    client.post(
        f"/api/v1/mail-connections/{s2['connection_id']}/callback",
        headers=h_a,
        json={"state": s2["state"], "code": "code-2", "account_binding": "acct-graph"},
    )
    mail_adapter.forced_fetch_outcome = "AUTH_REVOKED"
    auth_rev_res = client.post(f"/api/v1/mail-connections/{s2['connection_id']}/sync", headers=h_a)
    assert auth_rev_res.status_code == 401
    assert auth_rev_res.json()["code"] == "OAUTH_TOKEN_REVOKED"


def test_tc24_tracking_dedupe_out_of_order_timeout_stale_and_no_guessed_eta(
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    tmp_path: object,
) -> None:
    tracking_adapter = MockCarrierTrackingAdapter()
    _, client = _p1_client(
        sqlite_engine,
        tmp_path,
        enable_native_mail=False,
        enable_carrier_tracking=True,
        tracking_adapter=tracking_adapter,
    )
    coord_tok = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Alpha Coordinator",
        mfa_verified=False,
    )
    h_coord = {
        "Authorization": f"Bearer {coord_tok}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }

    cust = client.post(
        "/api/v1/customers",
        headers=h_coord,
        json={
            "name": "Tracking Co",
            "external_ref": "CUST-TRK-1",
            "contact_email": "trk@alpha.example.invalid",
        },
    ).json()
    shipment = client.post(
        "/api/v1/shipments",
        headers=h_coord,
        json={
            "customer_id": cust["id"],
            "external_ref": "SHP-TRK-100",
            "mode": "ocean",
            "origin_code": "DEHAM",
            "destination_code": "USNYC",
        },
    ).json()
    shp_id = shipment["id"]

    # 1. Newer event arrives first with explicit observed ETA; duplicates deduplicate.
    now = datetime.now(tz=UTC)
    eta_latest = (now + timedelta(days=5)).replace(microsecond=0)
    eta_older = (now + timedelta(days=8)).replace(microsecond=0)
    tracking_adapter.scripted_events = [
        ObservedTrackingEvent(
            provider_name="mock_dcsa",
            provider_event_id="evt-newer-2",
            event_code="IN_TRANSIT",
            normalized_status="in_transit",
            location_code="NLRTM",
            event_timezone="Europe/Amsterdam",
            event_timestamp=now - timedelta(hours=2),
            observed_eta=eta_latest,
        ),
        ObservedTrackingEvent(
            provider_name="mock_dcsa",
            provider_event_id="evt-newer-2",
            event_code="IN_TRANSIT",
            normalized_status="in_transit",
            location_code="NLRTM",
            event_timezone="Europe/Amsterdam",
            event_timestamp=now - timedelta(hours=2),
            observed_eta=eta_latest,
        ),
    ]
    sync_new = client.post(f"/api/v1/shipments/{shp_id}/tracking/sync", headers=h_coord)
    assert sync_new.status_code == 200
    body_new = sync_new.json()
    assert body_new["ingested_new_count"] == 1
    assert body_new["deduplicated_count"] == 1
    assert body_new["is_stale"] is False
    assert datetime.fromisoformat(body_new["observed_eta"]) == eta_latest

    # 2. Out-of-order late historical event (30h old, eta_older) MUST NOT overwrite newer ETA.
    tracking_adapter.scripted_events = [
        ObservedTrackingEvent(
            provider_name="mock_dcsa",
            provider_event_id="evt-older-1",
            event_code="LOADED",
            normalized_status="booked",
            location_code="DEHAM",
            event_timezone="Europe/Berlin",
            event_timestamp=now - timedelta(hours=30),
            observed_eta=eta_older,
        )
    ]
    sync_old = client.post(f"/api/v1/shipments/{shp_id}/tracking/sync", headers=h_coord)
    assert sync_old.status_code == 200
    body_old = sync_old.json()
    assert len(body_old["events"]) == 2
    assert body_old["events"][0]["provider_event_id"] == "evt-newer-2"
    assert datetime.fromisoformat(body_old["observed_eta"]) == eta_latest

    # 3. Provider timeout returns 504 cleanly while preserving existing observed events.
    tracking_adapter.forced_outcome = "TIMEOUT"
    timeout_res = client.post(f"/api/v1/shipments/{shp_id}/tracking/sync", headers=h_coord)
    assert timeout_res.status_code == 504
    assert timeout_res.json()["code"] == "TRACKING_PROVIDER_TIMEOUT"

    # 4. Separate shipment with stale (> 24h) event & missing ETA never guesses ETA & flags stale.
    shp2 = client.post(
        "/api/v1/shipments",
        headers=h_coord,
        json={
            "customer_id": cust["id"],
            "external_ref": "SHP-STALE-200",
            "mode": "air",
            "origin_code": "FRA",
            "destination_code": "ORD",
        },
    ).json()
    tracking_adapter.forced_outcome = "OK"
    tracking_adapter.scripted_events = [
        ObservedTrackingEvent(
            provider_name="mock_iata_one",
            provider_event_id="evt-stale-only",
            event_code="DEPARTED",
            normalized_status="in_transit",
            location_code="EDDF",
            event_timezone="Europe/Berlin",
            event_timestamp=now - timedelta(hours=36),
            observed_eta=None,
        )
    ]
    stale_res = client.post(f"/api/v1/shipments/{shp2['id']}/tracking/sync", headers=h_coord)
    assert stale_res.status_code == 200
    stale_body = stale_res.json()
    assert stale_body["is_stale"] is True
    assert stale_body["observed_eta"] is None
    assert "older than 24h" in stale_body["stale_reason"]
