"""FR-03: inviting people, accepting and cancelling invitations, and removing members."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from app.audit.models import AuditEvent
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.database import build_session_factory
from app.organizations.models import Invitation, Membership
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants

INVITATIONS = "/api/v1/memberships/invitations"
EMAIL = "new.person@alpha.example.invalid"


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


def _invite(client: TestClient, admin: dict[str, str], email: str = EMAIL) -> Any:
    return client.post(INVITATIONS, headers=admin, json={"email": email, "role": "coordinator"})


def _accept(client: TestClient, headers: dict[str, str], invitation_id: str) -> Any:
    return client.post(f"{INVITATIONS}/{invitation_id}/accept", headers=headers)


def _expire(engine: Engine, invitation_id: str) -> None:
    with build_session_factory(engine)() as db:
        row = db.scalar(select(Invitation).where(Invitation.id == uuid.UUID(invitation_id)))
        assert row is not None
        row.expires_at = datetime.now(tz=UTC) - timedelta(minutes=1)
        db.commit()


@pytest.fixture
def admin(mock_oidc: MockOIDCAdapter, seeded_tenants: SeededTenants) -> dict[str, str]:
    return _headers(mock_oidc, seeded_tenants.tenant_a_id)


@pytest.fixture
def invitee(mock_oidc: MockOIDCAdapter, seeded_tenants: SeededTenants) -> dict[str, str]:
    return _headers(mock_oidc, seeded_tenants.tenant_a_id, subject="sub-new", email=EMAIL)


def test_invitations_are_listed_newest_first_for_one_tenant(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    admin: dict[str, str],
) -> None:
    ids = [_invite(client, admin, f"p{n}@alpha.example.invalid").json()["id"] for n in range(3)]

    listed: list[str] = []
    cursor = None
    while True:
        params = {"limit": "2"} | ({"cursor": cursor} if cursor else {})
        page = client.get(INVITATIONS, headers=admin, params=params).json()
        listed += [item["id"] for item in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert listed == ids[::-1]

    admin_b = _headers(
        mock_oidc,
        seeded_tenants.tenant_b_id,
        subject="sub-admin-b",
        email="admin@beta.example.invalid",
    )
    assert client.get(INVITATIONS, headers=admin_b).json()["items"] == []
    denied = client.delete(f"{INVITATIONS}/{ids[0]}", headers=admin_b)
    assert (denied.status_code, denied.json()["code"]) == (404, "INVITATION_NOT_FOUND")


def test_only_a_tenant_admin_can_list_or_cancel(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    admin: dict[str, str],
) -> None:
    invitation_id = _invite(client, admin).json()["id"]
    member = _headers(
        mock_oidc,
        seeded_tenants.tenant_a_id,
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
    )
    for role in ("coordinator", "manager"):
        if role == "manager":
            client.patch(
                f"/api/v1/memberships/{seeded_tenants.coord_a_membership_id}",
                headers=admin,
                json={"role": role, "expected_version": 1},
            )
        for res in (
            client.get(INVITATIONS, headers=member),
            client.delete(f"{INVITATIONS}/{invitation_id}", headers=member),
        ):
            assert (res.status_code, res.json()["code"]) == (403, "FORBIDDEN_ROLE")

    stale = _headers(mock_oidc, seeded_tenants.tenant_a_id, signed_in_seconds_ago=901)
    res = client.delete(f"{INVITATIONS}/{invitation_id}", headers=stale)
    assert (res.status_code, res.json()["code"]) == (403, "REAUTHENTICATION_REQUIRED")


def test_a_cancelled_invitation_cannot_be_accepted(
    client: TestClient,
    sqlite_engine: Engine,
    admin: dict[str, str],
    invitee: dict[str, str],
) -> None:
    invitation_id = _invite(client, admin).json()["id"]
    for _ in range(2):  # Repeating the cancellation changes nothing.
        res = client.delete(f"{INVITATIONS}/{invitation_id}", headers=admin)
        assert (res.status_code, res.json()["status"]) == (200, "revoked")
    assert _accept(client, invitee, invitation_id).status_code == 404
    # The same person can be invited again.
    assert _invite(client, admin).status_code == 201

    with build_session_factory(sqlite_engine)() as db:
        events = db.scalars(
            select(AuditEvent).where(AuditEvent.action == "membership.invitation_cancelled")
        ).all()
        assert [event.resource_id for event in events] == [invitation_id]


def test_an_accepted_invitation_cannot_be_cancelled(
    client: TestClient, admin: dict[str, str], invitee: dict[str, str]
) -> None:
    invitation_id = _invite(client, admin).json()["id"]
    assert _accept(client, invitee, invitation_id).status_code == 200
    res = client.delete(f"{INVITATIONS}/{invitation_id}", headers=admin)
    assert (res.status_code, res.json()["code"]) == (409, "INVITATION_ALREADY_ACCEPTED")
    assert _accept(client, invitee, invitation_id).status_code == 404


def test_an_expired_invitation_does_not_block_a_new_one(
    client: TestClient,
    sqlite_engine: Engine,
    admin: dict[str, str],
    invitee: dict[str, str],
) -> None:
    first = _invite(client, admin).json()["id"]
    blocked = _invite(client, admin)
    assert (blocked.status_code, blocked.json()["code"]) == (409, "INVITATION_EXISTS")

    _expire(sqlite_engine, first)
    (listed,) = client.get(INVITATIONS, headers=admin).json()["items"]
    assert listed["status"] == "expired"
    assert _invite(client, admin).status_code == 201
    assert _accept(client, invitee, first).status_code == 404


def test_accepting_an_expired_invitation_is_refused(
    client: TestClient,
    sqlite_engine: Engine,
    admin: dict[str, str],
    invitee: dict[str, str],
) -> None:
    invitation_id = _invite(client, admin).json()["id"]
    _expire(sqlite_engine, invitation_id)
    res = _accept(client, invitee, invitation_id)
    assert (res.status_code, res.json()["code"]) == (422, "INVITATION_EXPIRED")


def test_an_active_member_cannot_be_invited(client: TestClient, admin: dict[str, str]) -> None:
    res = _invite(client, admin, "Coord@Alpha.example.invalid")
    assert (res.status_code, res.json()["code"]) == (409, "MEMBERSHIP_EXISTS")
    # Membership in another workspace is not disclosed.
    assert _invite(client, admin, "admin@beta.example.invalid").status_code == 201


def test_acceptance_requires_a_verified_email(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
    admin: dict[str, str],
    invitee: dict[str, str],
) -> None:
    invitation_id = _invite(client, admin).json()["id"]
    unverified = _headers(
        mock_oidc,
        seeded_tenants.tenant_a_id,
        subject="sub-impostor",
        email=EMAIL,
        email_verified=False,
    )
    res = _accept(client, unverified, invitation_id)
    assert (res.status_code, res.json()["code"]) == (403, "EMAIL_NOT_VERIFIED")
    with build_session_factory(sqlite_engine)() as db:
        stmt = select(Membership).where(Membership.role == "coordinator")
        assert len(db.scalars(stmt).all()) == 1
    assert _accept(client, invitee, invitation_id).status_code == 200


def test_acceptance_uses_the_current_email_not_the_first_sign_in(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    admin: dict[str, str],
    invitee: dict[str, str],
) -> None:
    # First sign-in stores EMAIL; the identity provider later reports a different address.
    assert client.get("/api/v1/me", headers=invitee).status_code == 200
    renamed = _headers(
        mock_oidc,
        seeded_tenants.tenant_a_id,
        subject="sub-new",
        email="renamed@alpha.example.invalid",
    )
    old = _invite(client, admin).json()["id"]
    res = _accept(client, renamed, old)
    assert (res.status_code, res.json()["code"]) == (403, "INVITATION_EMAIL_MISMATCH")
    new = _invite(client, admin, "renamed@alpha.example.invalid").json()["id"]
    assert _accept(client, renamed, new).status_code == 200


def test_a_removed_member_loses_access_and_can_only_return_by_a_new_invitation(
    client: TestClient,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
    admin: dict[str, str],
    invitee: dict[str, str],
) -> None:
    invitation_id = _invite(client, admin).json()["id"]
    membership_id = _accept(client, invitee, invitation_id).json()["id"]
    assert client.get("/api/v1/inbound-aliases", headers=invitee).status_code == 200

    # A leftover invitation for the same address, as older versions allowed.
    leftover = uuid.uuid4()
    with build_session_factory(sqlite_engine)() as db:
        db.add(
            Invitation(
                tenant_id=seeded_tenants.tenant_a_id,
                id=leftover,
                email=EMAIL,
                role="tenant_admin",
                status="pending",
                invited_by_membership_id=seeded_tenants.admin_a_membership_id,
                expires_at=datetime.now(tz=UTC) + timedelta(hours=1),
            )
        )
        db.commit()

    assert (
        client.delete(f"/api/v1/memberships/{membership_id}", headers=admin).status_code == 200
    )
    assert client.get("/api/v1/inbound-aliases", headers=invitee).status_code == 403
    for used in (invitation_id, str(leftover)):
        assert _accept(client, invitee, used).status_code == 404

    again = _invite(client, admin).json()["id"]
    res = _accept(client, invitee, again)
    assert (res.status_code, res.json()["id"]) == (200, membership_id)
