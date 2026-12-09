"""UX shipment detail: manual milestone history projected from the append-only audit trail."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.audit.models import AuditEvent
from app.auth.mock_oidc import MockOIDCAdapter
from app.shipments.router import project_shipment_milestone
from fastapi.testclient import TestClient
from tests.conftest import SeededTenants


def _headers(
    mock_oidc: MockOIDCAdapter, tenant_id: uuid.UUID, subject: str, email: str
) -> dict[str, str]:
    token = mock_oidc.issue_mock_token(
        subject=subject, email=email, display_name="Synthetic User", mfa_verified=True
    )
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": str(tenant_id)}


def _create_shipment(client: TestClient, headers: dict[str, str]) -> str:
    cust = client.post(
        "/api/v1/customers",
        headers=headers,
        json={
            "name": "History Synthetic Ltd",
            "external_ref": "CUST-HIST-1",
            "contact_email": "ops@history.example.invalid",
        },
    )
    assert cust.status_code == 201
    sh = client.post(
        "/api/v1/shipments",
        headers=headers,
        json={
            "customer_id": cust.json()["id"],
            "external_ref": "SHP-HIST-001",
            "mode": "air",
            "origin_code": "FRA",
            "destination_code": "ORD",
        },
    )
    assert sh.status_code == 201
    return str(sh.json()["id"])


def test_history_lists_manual_milestones_oldest_first_with_actor(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    h_a = _headers(
        mock_oidc, seeded_tenants.tenant_a_id, "sub-coord-a", "coord@alpha.example.invalid"
    )
    sh_id = _create_shipment(client, h_a)
    for version, nxt in ((1, "booked"), (2, "in_transit")):
        res = client.patch(
            f"/api/v1/shipments/{sh_id}",
            headers={**h_a, "If-Match": str(version)},
            json={"expected_version": version, "status": nxt},
        )
        assert res.status_code == 200

    history = client.get(f"/api/v1/shipments/{sh_id}/history", headers=h_a)
    assert history.status_code == 200
    body = history.json()
    assert body["shipment_id"] == sh_id
    assert body["truncated"] is False
    assert [
        (m["event"], m["from_status"], m["to_status"], m["version"]) for m in body["milestones"]
    ] == [
        ("created", None, "planned", 1),
        ("updated", "planned", "booked", 2),
        ("updated", "booked", "in_transit", 3),
    ]
    assert {m["actor_user_id"] for m in body["milestones"]} == {str(seeded_tenants.coord_a_user_id)}
    assert set(body["milestones"][0]) == {
        "event",
        "from_status",
        "to_status",
        "version",
        "actor_user_id",
        "recorded_at",
    }


def test_history_is_tenant_scoped_and_role_checked(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    h_a = _headers(
        mock_oidc, seeded_tenants.tenant_a_id, "sub-coord-a", "coord@alpha.example.invalid"
    )
    sh_id = _create_shipment(client, h_a)

    missing = client.get(f"/api/v1/shipments/{uuid.uuid4()}/history", headers=h_a)
    assert missing.status_code == 404
    assert missing.json()["code"] == "SHIPMENT_NOT_FOUND"

    # Tenant B admin is not a member of tenant A.
    h_b_on_a = _headers(
        mock_oidc, seeded_tenants.tenant_a_id, "sub-admin-b", "admin@beta.example.invalid"
    )
    assert client.get(f"/api/v1/shipments/{sh_id}/history", headers=h_b_on_a).status_code == 403

    # Tenant A admin lacks the shipment read role.
    h_admin_a = _headers(
        mock_oidc, seeded_tenants.tenant_a_id, "sub-admin-a", "admin@alpha.example.invalid"
    )
    assert client.get(f"/api/v1/shipments/{sh_id}/history", headers=h_admin_a).status_code == 403


def _event(
    action: str, delta: object, actor_kind: str = "user", actor_id: str | None = None
) -> AuditEvent:
    return AuditEvent(
        tenant_id=uuid.uuid4(),
        id=uuid.uuid4(),
        actor_kind=actor_kind,
        actor_id=actor_id or str(uuid.uuid4()),
        action=action,
        resource_type="shipment",
        resource_id=str(uuid.uuid4()),
        correlation_id="corr",
        policy_result="allowed",
        redacted_delta=delta,
        created_at=datetime(2026, 12, 9, tzinfo=UTC),
    )


def test_projection_exposes_only_allowlisted_and_well_formed_values() -> None:
    noisy = project_shipment_milestone(
        _event(
            "shipment.updated",
            {
                "from_status": "booked",
                "to_status": "<script>",
                "version": True,
                "contact_email": "secret@example.invalid",
            },
            actor_id="not-a-uuid",
        )
    )
    assert noisy.model_dump() == {
        "event": "updated",
        "from_status": "booked",
        "to_status": None,
        "version": None,
        "actor_user_id": None,
        "recorded_at": datetime(2026, 12, 9, tzinfo=UTC),
    }

    system = project_shipment_milestone(
        _event("shipment.created", "not-a-dict", actor_kind="system", actor_id=str(uuid.uuid4()))
    )
    assert (system.event, system.to_status, system.version, system.actor_user_id) == (
        "created",
        None,
        1,
        None,
    )
