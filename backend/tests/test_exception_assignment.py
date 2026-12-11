"""FR-18: assigning exceptions and who may resolve an assigned one."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.database import build_session_factory
from app.organizations.models import Membership, User
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants


def _headers(
    oidc: MockOIDCAdapter,
    tenant_id: uuid.UUID,
    subject: str = "sub-coord-a",
    email: str = "coord@alpha.example.invalid",
) -> dict[str, str]:
    token = oidc.issue_mock_token(subject=subject, email=email, display_name="Person")
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": str(tenant_id)}


def _member(engine: Engine, seeded: SeededTenants, role: str) -> uuid.UUID:
    user_id = uuid.uuid4()
    with build_session_factory(engine)() as db:
        issuer = db.scalar(select(User.issuer).where(User.id == seeded.coord_a_user_id))
        db.add(
            User(
                id=user_id,
                issuer=issuer,
                subject=f"sub-{role}",
                email=f"{role}@alpha.example.invalid",
                display_name=f"Sample {role}",
            )
        )
        db.flush()
        db.add(
            Membership(
                tenant_id=seeded.tenant_a_id,
                id=uuid.uuid4(),
                user_id=user_id,
                role=role,
                status="active",
            )
        )
        db.commit()
    return user_id


@pytest.fixture
def coord(mock_oidc: MockOIDCAdapter, seeded_tenants: SeededTenants) -> dict[str, str]:
    return _headers(mock_oidc, seeded_tenants.tenant_a_id)


@pytest.fixture
def exception_id(client: TestClient, coord: dict[str, str]) -> str:
    res = client.post(
        "/api/v1/exceptions",
        headers=coord,
        json={
            "linked_type": "shipment",
            "linked_id": str(uuid.uuid4()),
            "kind": "manual_check",
            "summary": "Confirm the package count",
        },
    )
    assert res.status_code == 201
    return str(res.json()["id"])


def _assign(
    client: TestClient, headers: dict[str, str], exc: str, user_id: uuid.UUID, version: int = 1
) -> Any:
    return client.post(
        f"/api/v1/exceptions/{exc}/assign",
        headers=headers,
        json={"assigned_to_user_id": str(user_id), "expected_version": version},
    )


def _resolve(client: TestClient, headers: dict[str, str], exc: str, version: int) -> Any:
    return client.post(
        f"/api/v1/exceptions/{exc}/resolve",
        headers=headers,
        json={"resolution_reason": "Counted again", "expected_version": version},
    )


def test_assignees_are_active_members_who_can_work_on_exceptions(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
    coord: dict[str, str],
) -> None:
    reviewer = _member(sqlite_engine, seeded_tenants, "reviewer")
    with build_session_factory(sqlite_engine)() as db:
        removed = _member(sqlite_engine, seeded_tenants, "manager")
        row = db.scalar(select(Membership).where(Membership.user_id == removed))
        assert row is not None
        row.status = "revoked"
        db.commit()

    res = client.get("/api/v1/exceptions/assignees", headers=coord)
    assert res.status_code == 200
    assert {row["user_id"] for row in res.json()} == {
        str(seeded_tenants.coord_a_user_id),
        str(reviewer),
    }
    # No contact details: coordinators may not read the member list.
    assert all(set(row) == {"user_id", "display_name", "role"} for row in res.json())

    admin = _headers(
        mock_oidc, seeded_tenants.tenant_a_id, "sub-admin-a", "admin@alpha.example.invalid"
    )
    assert client.get("/api/v1/exceptions/assignees", headers=admin).status_code == 403


def test_invalid_assignments_are_refused(
    client: TestClient,
    seeded_tenants: SeededTenants,
    coord: dict[str, str],
    exception_id: str,
) -> None:
    admin = _assign(client, coord, exception_id, seeded_tenants.admin_a_user_id)
    assert (admin.status_code, admin.json()["code"]) == (422, "ASSIGNEE_ROLE_NOT_PERMITTED")
    outsider = _assign(client, coord, exception_id, seeded_tenants.admin_b_user_id)
    assert (outsider.status_code, outsider.json()["code"]) == (422, "ASSIGNEE_NOT_ACTIVE_MEMBER")
    stale = _assign(client, coord, exception_id, seeded_tenants.coord_a_user_id, 9)
    assert (stale.status_code, stale.json()["code"]) == (409, "EXCEPTION_VERSION_CONFLICT")
    missing = _assign(client, coord, str(uuid.uuid4()), seeded_tenants.coord_a_user_id)
    assert missing.status_code == 404

    assert _resolve(client, coord, exception_id, 1).status_code == 200
    late = _assign(client, coord, exception_id, seeded_tenants.coord_a_user_id, 2)
    assert (late.status_code, late.json()["code"]) == (409, "EXCEPTION_ALREADY_RESOLVED")


def test_repeating_an_assignment_changes_nothing(
    client: TestClient,
    seeded_tenants: SeededTenants,
    coord: dict[str, str],
    exception_id: str,
) -> None:
    assert _assign(client, coord, exception_id, seeded_tenants.coord_a_user_id).status_code == 200
    again = _assign(client, coord, exception_id, seeded_tenants.coord_a_user_id, 2).json()
    assert again["version"] == 2
    assert [entry["action"] for entry in again["history_json"]] == ["opened", "assigned"]


def test_only_the_assignee_or_a_manager_resolves_an_assigned_exception(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
    coord: dict[str, str],
    exception_id: str,
) -> None:
    reviewer_id = _member(sqlite_engine, seeded_tenants, "reviewer")
    _member(sqlite_engine, seeded_tenants, "manager")
    tenant = seeded_tenants.tenant_a_id
    reviewer = _headers(mock_oidc, tenant, "sub-reviewer", "reviewer@alpha.example.invalid")
    manager = _headers(mock_oidc, tenant, "sub-manager", "manager@alpha.example.invalid")

    assert _assign(client, coord, exception_id, reviewer_id).status_code == 200
    denied = _resolve(client, coord, exception_id, 2)
    assert (denied.status_code, denied.json()["code"]) == (403, "EXCEPTION_ASSIGNED_TO_ANOTHER")
    current = client.get(f"/api/v1/exceptions/{exception_id}", headers=coord).json()
    assert (current["state"], current["version"]) == ("open", 2)

    assert _resolve(client, reviewer, exception_id, 2).status_code == 200
    reopened = client.post(
        f"/api/v1/exceptions/{exception_id}/reopen",
        headers=coord,
        json={"reason": "New packing list", "expected_version": 3},
    )
    assert reopened.status_code == 200
    assert _resolve(client, manager, exception_id, 4).status_code == 200
