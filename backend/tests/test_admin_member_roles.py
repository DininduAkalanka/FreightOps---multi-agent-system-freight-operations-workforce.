"""FR-03/FR-23/NFR-08: member role changes, usage limit and recent sign-in for sensitive actions."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from app.audit.models import AuditEvent
from app.auth.mock_oidc import MockOIDCAdapter
from app.auth.ports import parse_auth_time
from app.core.database import build_session_factory
from app.organizations.models import Membership, User
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants


def _headers(
    oidc: MockOIDCAdapter,
    tenant_id: uuid.UUID,
    *,
    subject: str = "sub-admin-a",
    email: str = "admin@alpha.example.invalid",
    **token_options: Any,
) -> dict[str, str]:
    token = oidc.issue_mock_token(
        subject=subject, email=email, display_name="Person", **token_options
    )
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": str(tenant_id)}


def _change(
    client: TestClient,
    headers: dict[str, str],
    membership_id: uuid.UUID,
    role: str,
    version: int = 1,
) -> Any:
    return client.patch(
        f"/api/v1/memberships/{membership_id}",
        headers=headers,
        json={"role": role, "expected_version": version},
    )


def _add_admin(engine: Engine, seeded: SeededTenants, issuer: str) -> uuid.UUID:
    user_id, membership_id = uuid.uuid4(), uuid.uuid4()
    with build_session_factory(engine)() as db:
        db.add(
            User(
                id=user_id,
                issuer=issuer,
                subject="sub-admin-a2",
                email="admin2@alpha.example.invalid",
                display_name="Second Admin",
            )
        )
        db.flush()
        db.add(
            Membership(
                tenant_id=seeded.tenant_a_id,
                id=membership_id,
                user_id=user_id,
                role="tenant_admin",
                status="active",
            )
        )
        db.commit()
    return membership_id


def test_role_change_applies_immediately_and_is_audited(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    admin = _headers(mock_oidc, seeded_tenants.tenant_a_id)
    coord = _headers(
        mock_oidc,
        seeded_tenants.tenant_a_id,
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
    )
    assert client.get("/api/v1/audit", headers=coord).status_code == 403

    res = _change(client, admin, seeded_tenants.coord_a_membership_id, "manager")
    assert res.status_code == 200
    assert (res.json()["role"], res.json()["version"]) == ("manager", 2)
    # The member's existing token carries the new role at once.
    assert client.get("/api/v1/memberships/tenant", headers=coord).status_code == 200

    # Repeating the same role changes nothing and adds no audit event.
    again = _change(client, admin, seeded_tenants.coord_a_membership_id, "manager", 2)
    assert (again.status_code, again.json()["version"]) == (200, 2)

    with build_session_factory(sqlite_engine)() as db:
        (event,) = db.scalars(
            select(AuditEvent).where(AuditEvent.action == "membership.role_changed")
        ).all()
        assert event.actor_id == str(seeded_tenants.admin_a_user_id)
        assert event.resource_id == str(seeded_tenants.coord_a_membership_id)


def test_only_a_tenant_admin_can_change_roles(
    client: TestClient, mock_oidc: MockOIDCAdapter, seeded_tenants: SeededTenants
) -> None:
    coord = _headers(
        mock_oidc,
        seeded_tenants.tenant_a_id,
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
    )
    target = seeded_tenants.coord_a_membership_id
    assert _change(client, coord, target, "tenant_admin").json()["code"] == "FORBIDDEN_ROLE"
    admin = _headers(mock_oidc, seeded_tenants.tenant_a_id)
    assert _change(client, admin, target, "manager").status_code == 200
    res = _change(client, coord, target, "tenant_admin", 2)
    assert (res.status_code, res.json()["code"]) == (403, "FORBIDDEN_ROLE")


def test_role_change_is_limited_to_the_active_tenant(
    client: TestClient, mock_oidc: MockOIDCAdapter, seeded_tenants: SeededTenants
) -> None:
    admin = _headers(mock_oidc, seeded_tenants.tenant_a_id)
    res = _change(client, admin, seeded_tenants.admin_b_membership_id, "coordinator")
    assert (res.status_code, res.json()["code"]) == (404, "MEMBERSHIP_NOT_FOUND")


def test_invalid_role_changes_are_rejected(
    client: TestClient, mock_oidc: MockOIDCAdapter, seeded_tenants: SeededTenants
) -> None:
    admin = _headers(mock_oidc, seeded_tenants.tenant_a_id)
    own = _change(client, admin, seeded_tenants.admin_a_membership_id, "reviewer")
    assert (own.status_code, own.json()["code"]) == (422, "OWN_ROLE_CHANGE_FORBIDDEN")

    target = seeded_tenants.coord_a_membership_id
    assert _change(client, admin, target, "superuser").status_code == 422
    stale = _change(client, admin, target, "manager", 7)
    assert (stale.status_code, stale.json()["code"]) == (409, "VERSION_CONFLICT")

    assert client.delete(f"/api/v1/memberships/{target}", headers=admin).status_code == 200
    revoked = _change(client, admin, target, "manager", 2)
    assert (revoked.status_code, revoked.json()["code"]) == (409, "MEMBERSHIP_NOT_ACTIVE")


def test_one_of_two_admins_can_be_demoted_but_never_the_last(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    admin = _headers(mock_oidc, seeded_tenants.tenant_a_id)
    issuer = client.get("/api/v1/me", headers=admin).json()["issuer"]
    second = _add_admin(sqlite_engine, seeded_tenants, issuer)
    second_headers = _headers(
        mock_oidc,
        seeded_tenants.tenant_a_id,
        subject="sub-admin-a2",
        email="admin2@alpha.example.invalid",
    )
    assert _change(client, admin, second, "manager").status_code == 200
    # The demoted admin cannot remove the remaining one.
    denied = _change(client, second_headers, seeded_tenants.admin_a_membership_id, "manager")
    assert denied.status_code == 403
    last = client.delete(
        f"/api/v1/memberships/{seeded_tenants.admin_a_membership_id}", headers=admin
    )
    assert (last.status_code, last.json()["code"]) == (422, "LAST_ADMIN_PROTECTED")


@pytest.mark.parametrize("seconds_ago", [901, 86_400, None, -3_600])
def test_sensitive_actions_require_a_recent_sign_in(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    seconds_ago: int | None,
) -> None:
    admin = _headers(mock_oidc, seeded_tenants.tenant_a_id, signed_in_seconds_ago=seconds_ago)
    target = seeded_tenants.coord_a_membership_id
    responses = [
        _change(client, admin, target, "manager"),
        client.delete(f"/api/v1/memberships/{target}", headers=admin),
        client.put("/api/v1/usage/quota", headers=admin, json={"monthly_ai_limit": 5}),
        client.post(
            "/api/v1/memberships/invitations",
            headers=admin,
            json={"email": "new@alpha.example.invalid", "role": "coordinator"},
        ),
        client.post(
            "/api/v1/inbound-aliases",
            headers=admin,
            json={
                "alias_address": "rfq@alpha.example.invalid",
                "provider_account_binding": "acct-1",
            },
        ),
        client.post("/api/v1/exports", headers=admin, json={}),
        client.post("/api/v1/privacy/restore-reconcile", headers=admin),
    ]
    for res in responses:
        assert (res.status_code, res.json()["code"]) == (403, "REAUTHENTICATION_REQUIRED")
    # Reading stays available, so an admin is not locked out of the workspace.
    assert client.get("/api/v1/memberships/tenant", headers=admin).status_code == 200
    assert client.get("/api/v1/exports", headers=admin).status_code == 200


def test_a_sign_in_within_the_limit_is_accepted(
    client: TestClient, mock_oidc: MockOIDCAdapter, seeded_tenants: SeededTenants
) -> None:
    admin = _headers(mock_oidc, seeded_tenants.tenant_a_id, signed_in_seconds_ago=600)
    res = client.put("/api/v1/usage/quota", headers=admin, json={"monthly_ai_limit": 250})
    assert (res.status_code, res.json()["monthly_ai_limit"]) == (200, 250)


def test_usage_limit_requires_mfa_from_managers(
    client: TestClient, mock_oidc: MockOIDCAdapter, seeded_tenants: SeededTenants
) -> None:
    admin = _headers(mock_oidc, seeded_tenants.tenant_a_id)
    _change(client, admin, seeded_tenants.coord_a_membership_id, "manager")
    manager = _headers(
        mock_oidc,
        seeded_tenants.tenant_a_id,
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        mfa_verified=False,
    )
    res = client.put("/api/v1/usage/quota", headers=manager, json={"monthly_ai_limit": 5})
    assert (res.status_code, res.json()["code"]) == (403, "MFA_REQUIRED")


def test_browser_may_send_the_usage_limit_request(client: TestClient) -> None:
    res = client.options(
        "/api/v1/usage/quota",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "PUT"},
    )
    assert res.status_code == 200
    assert "PUT" in res.headers["access-control-allow-methods"]


@pytest.mark.parametrize(
    ("claims", "expected"),
    [
        ({"auth_time": 1_700_000_000, "iat": 5}, 1_700_000_000),
        ({"iat": 1_700_000_000}, None),
        ({"auth_time": "1700000000"}, None),
        ({"auth_time": True}, None),
    ],
)
def test_only_a_valid_auth_time_claim_counts_as_a_sign_in(
    claims: dict[str, Any], expected: int | None
) -> None:
    assert parse_auth_time(claims) == expected
