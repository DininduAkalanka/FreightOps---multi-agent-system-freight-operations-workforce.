"""TC-02, TC-03, TC-19, TC-35: Tenant isolation, invite/revoke, audit redaction, idempotency."""

from __future__ import annotations

import uuid

from app.audit.service import redact_audit_value
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.database import build_session_factory
from app.core.idempotency import hash_request_payload
from app.organizations.models import Invitation
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants


def _auth_headers(token: str, tenant_id: uuid.UUID | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if tenant_id is not None:
        headers["X-Tenant-ID"] = str(tenant_id)
    return headers


def test_tc02_cross_tenant_access_denied_without_disclosure(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    admin_a = mock_oidc.issue_mock_token(
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Alpha Admin",
        mfa_verified=True,
    )

    # Tenant A admin tries to access Tenant B context.
    res_cross = client.get(
        "/api/v1/audit",
        headers=_auth_headers(admin_a, seeded_tenants.tenant_b_id),
    )
    assert res_cross.status_code == 403
    assert res_cross.json()["code"] == "TENANT_ACCESS_DENIED"

    # Tenant A admin tries to revoke Tenant B's membership ID while scoped to Tenant A.
    res_idor = client.delete(
        f"/api/v1/memberships/{seeded_tenants.admin_b_membership_id}",
        headers=_auth_headers(admin_a, seeded_tenants.tenant_a_id),
    )
    assert res_idor.status_code == 404

    # Missing or invalid X-Tenant-ID rejected cleanly.
    res_missing = client.get("/api/v1/audit", headers=_auth_headers(admin_a))
    assert res_missing.status_code == 400
    res_bad_uuid = client.get(
        "/api/v1/audit",
        headers={"Authorization": f"Bearer {admin_a}", "X-Tenant-ID": "not-a-uuid"},
    )
    assert res_bad_uuid.status_code == 400


def test_tc03_invite_accept_revoke_and_last_admin_protection(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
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
        mfa_verified=True,
    )

    # Coordinator cannot invite members.
    denied_invite = client.post(
        "/api/v1/memberships/invitations",
        headers=_auth_headers(coord_a, seeded_tenants.tenant_a_id),
        json={"email": "new.ops@alpha.example.invalid", "role": "coordinator"},
    )
    assert denied_invite.status_code == 403
    assert denied_invite.json()["code"] == "FORBIDDEN_ROLE"

    # Admin invites new pricing officer with Idempotency-Key.
    invite_payload = {"email": "pricing@alpha.example.invalid", "role": "pricing_officer"}
    invite_headers = {
        **_auth_headers(admin_a, seeded_tenants.tenant_a_id),
        "Idempotency-Key": "inv-key-001",
    }
    inv_1 = client.post(
        "/api/v1/memberships/invitations",
        headers=invite_headers,
        json=invite_payload,
    )
    assert inv_1.status_code == 201
    invitation_id = inv_1.json()["id"]

    # Idempotent replay returns identical invitation.
    inv_replay = client.post(
        "/api/v1/memberships/invitations",
        headers=invite_headers,
        json=invite_payload,
    )
    assert inv_replay.status_code == 201
    assert inv_replay.json()["id"] == invitation_id

    # Same Idempotency-Key with different payload returns 409 conflict.
    inv_conflict = client.post(
        "/api/v1/memberships/invitations",
        headers=invite_headers,
        json={"email": "other@alpha.example.invalid", "role": "coordinator"},
    )
    assert inv_conflict.status_code == 409
    assert inv_conflict.json()["code"] == "IDEMPOTENCY_CONFLICT"

    # Wrong user cannot accept invitation.
    wrong_user_accept = client.post(
        f"/api/v1/memberships/invitations/{invitation_id}/accept",
        headers=_auth_headers(coord_a, seeded_tenants.tenant_a_id),
    )
    assert wrong_user_accept.status_code == 403

    # Matching user accepts invitation.
    invited_token = mock_oidc.issue_mock_token(
        subject="sub-pricing-a",
        email="pricing@alpha.example.invalid",
        display_name="Alpha Pricing",
        mfa_verified=True,
    )
    accepted = client.post(
        f"/api/v1/memberships/invitations/{invitation_id}/accept",
        headers=_auth_headers(invited_token, seeded_tenants.tenant_a_id),
    )
    assert accepted.status_code == 200
    new_membership_id = accepted.json()["id"]

    # Revoke coordinator membership -> immediate denial on subsequent requests.
    revoked = client.delete(
        f"/api/v1/memberships/{seeded_tenants.coord_a_membership_id}",
        headers=_auth_headers(admin_a, seeded_tenants.tenant_a_id),
    )
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"

    denied_after_revoke = client.get(
        "/api/v1/inbound-aliases",
        headers=_auth_headers(coord_a, seeded_tenants.tenant_a_id),
    )
    assert denied_after_revoke.status_code == 403

    # Revoked user also no longer sees the revoked membership in /memberships.
    my_memberships = client.get("/api/v1/memberships", headers=_auth_headers(coord_a))
    assert my_memberships.status_code == 200
    assert my_memberships.json() == []

    # Last active tenant_admin cannot be revoked.
    last_admin_res = client.delete(
        f"/api/v1/memberships/{seeded_tenants.admin_a_membership_id}",
        headers=_auth_headers(admin_a, seeded_tenants.tenant_a_id),
    )
    assert last_admin_res.status_code == 422
    assert last_admin_res.json()["code"] == "LAST_ADMIN_PROTECTED"
    assert new_membership_id != str(seeded_tenants.admin_a_membership_id)


def test_tc03_inbound_alias_uniqueness_without_cross_tenant_disclosure(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    admin_a = mock_oidc.issue_mock_token(
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Alpha Admin",
        mfa_verified=True,
    )
    admin_b = mock_oidc.issue_mock_token(
        subject="sub-admin-b",
        email="admin@beta.example.invalid",
        display_name="Beta Admin",
        mfa_verified=True,
    )

    created = client.post(
        "/api/v1/inbound-aliases",
        headers={**_auth_headers(admin_a, seeded_tenants.tenant_a_id), "Idempotency-Key": "al-1"},
        json={
            "alias_address": "quotes@forwarding.example.invalid",
            "provider": "mock_forwarding",
            "provider_account_binding": "acct-a",
        },
    )
    assert created.status_code == 201

    # Tenant B tries to claim same alias -> 409 without disclosing Tenant A.
    dup = client.post(
        "/api/v1/inbound-aliases",
        headers=_auth_headers(admin_b, seeded_tenants.tenant_b_id),
        json={
            "alias_address": "quotes@forwarding.example.invalid",
            "provider": "mock_forwarding",
            "provider_account_binding": "acct-b",
        },
    )
    assert dup.status_code == 409
    assert dup.json()["code"] == "ALIAS_UNAVAILABLE"
    assert str(seeded_tenants.tenant_a_id) not in dup.text


def test_tc19_and_tc35_audit_pagination_cursor_tampering_and_redaction(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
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
        mfa_verified=True,
    )

    # Trigger denied action + allowed alias creation to generate audit events.
    client.get("/api/v1/audit", headers=_auth_headers(coord_a, seeded_tenants.tenant_a_id))
    client.post(
        "/api/v1/inbound-aliases",
        headers=_auth_headers(admin_a, seeded_tenants.tenant_a_id),
        json={
            "alias_address": "ops1@alpha.example.invalid",
            "provider": "mock_forwarding",
            "provider_account_binding": "acct-a",
        },
    )
    client.post(
        "/api/v1/inbound-aliases",
        headers=_auth_headers(admin_a, seeded_tenants.tenant_a_id),
        json={
            "alias_address": "ops2@alpha.example.invalid",
            "provider": "mock_forwarding",
            "provider_account_binding": "acct-a",
        },
    )

    page1 = client.get(
        "/api/v1/audit?limit=1",
        headers=_auth_headers(admin_a, seeded_tenants.tenant_a_id),
    )
    assert page1.status_code == 200
    body1 = page1.json()
    assert len(body1["items"]) == 1
    assert body1["has_more"] is True
    cursor = body1["next_cursor"]
    assert cursor is not None

    page2 = client.get(
        f"/api/v1/audit?limit=1&cursor={cursor}",
        headers=_auth_headers(admin_a, seeded_tenants.tenant_a_id),
    )
    assert page2.status_code == 200
    assert page2.json()["items"][0]["id"] != body1["items"][0]["id"]

    # Tampered cursor -> 400 INVALID_CURSOR (TC-35).
    bad_cursor = client.get(
        f"/api/v1/audit?cursor={cursor}tampered",
        headers=_auth_headers(admin_a, seeded_tenants.tenant_a_id),
    )
    assert bad_cursor.status_code == 400
    assert bad_cursor.json()["code"] == "INVALID_CURSOR"

    # Replaying /audit cursor against /inbound-aliases -> 400 INVALID_CURSOR.
    wrong_route_cursor = client.get(
        f"/api/v1/inbound-aliases?cursor={cursor}",
        headers=_auth_headers(admin_a, seeded_tenants.tenant_a_id),
    )
    assert wrong_route_cursor.status_code == 400

    # Deep audit redaction test (TC-19).
    redacted = redact_audit_value(
        {
            "nested": {"api_secret": "live-secret-123", "note": "Bearer abcdefghij12345"},
            "safe": "ok",
        }
    )
    assert redacted["nested"]["api_secret"] == "[REDACTED]"
    assert redacted["nested"]["note"] == "[REDACTED]"
    assert redacted["safe"] == "ok"


def test_idempotency_hash_is_deterministic_and_db_records_exist(
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    h1 = hash_request_payload({"b": 2, "a": 1})
    h2 = hash_request_payload({"a": 1, "b": 2})
    assert h1 == h2
    session_factory = build_session_factory(sqlite_engine)
    with session_factory() as db:
        invs = db.scalars(select(Invitation)).all()
        assert invs == []


def test_m1_tenant_members_listing_and_mock_token_endpoint(
    client: TestClient,
    seeded_tenants: SeededTenants,
) -> None:
    tok_res = client.post(
        "/api/v1/auth/mock-token",
        json={
            "subject": "sub-admin-a",
            "email": "admin@alpha.example.invalid",
            "display_name": "Alpha Admin",
            "mfa_verified": True,
        },
    )
    assert tok_res.status_code == 200
    assert tok_res.json()["mock"] is True
    token = tok_res.json()["access_token"]

    members_page1 = client.get(
        "/api/v1/memberships/tenant?limit=1",
        headers=_auth_headers(token, seeded_tenants.tenant_a_id),
    )
    assert members_page1.status_code == 200
    body1 = members_page1.json()
    assert len(body1["items"]) == 1
    assert body1["has_more"] is True

    members_page2 = client.get(
        f"/api/v1/memberships/tenant?limit=1&cursor={body1['next_cursor']}",
        headers=_auth_headers(token, seeded_tenants.tenant_a_id),
    )
    assert members_page2.status_code == 200
    assert len(members_page2.json()["items"]) == 1
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200
