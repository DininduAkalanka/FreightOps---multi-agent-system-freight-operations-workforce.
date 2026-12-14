"""FR-08 manual RFQ entry: route normalization, missing-field parity and email-link guards."""

from __future__ import annotations

import uuid
from typing import Any

from app.auth.mock_oidc import MockOIDCAdapter
from app.inquiries.schemas import ROUTE_NAMESPACES
from app.rates.importer import SUPPORTED_NAMESPACES
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants
from tests.test_m3_inquiries_api import _seed_email_row

_FULL_ROUTE: dict[str, Any] = {
    "mode": "ocean",
    "origin_code": "CNSHA",
    "origin_namespace": "UNLOCODE",
    "destination_code": "USLAX",
    "destination_namespace": "UNLOCODE",
    "gross_weight": "1200",
    "weight_unit": "kg",
}


def _headers(mock_oidc: MockOIDCAdapter, tenant_id: uuid.UUID) -> dict[str, str]:
    token = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Alpha Coordinator",
        mfa_verified=True,
    )
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": str(tenant_id)}


def test_route_namespaces_match_rate_import() -> None:
    assert ROUTE_NAMESPACES == SUPPORTED_NAMESPACES


def test_manual_entry_normalizes_route_and_confirms(
    client: TestClient, mock_oidc: MockOIDCAdapter, seeded_tenants: SeededTenants
) -> None:
    headers = _headers(mock_oidc, seeded_tenants.tenant_a_id)
    payload = {
        **_FULL_ROUTE,
        "origin_code": " cnsha ",
        "origin_namespace": "unlocode",
        "destination_code": "uslax",
    }
    res = client.post("/api/v1/inquiries", headers=headers, json=payload)
    assert res.status_code == 201, res.text
    created = res.json()
    rev = created["revisions"][0]
    assert rev["origin_code"] == "CNSHA"
    assert rev["origin_namespace"] == "UNLOCODE"
    assert rev["destination_code"] == "USLAX"
    assert rev["source_kind"] == "manual_fallback"
    assert created["missing_fields"] == []

    confirm = client.post(
        f"/api/v1/inquiries/{created['id']}/confirm",
        headers=headers,
        json={"revision": 1, "expected_version": 1},
    )
    assert confirm.status_code == 200
    assert confirm.json()["status"] == "confirmed"


def test_unpriceable_route_values_are_rejected(
    client: TestClient, mock_oidc: MockOIDCAdapter, seeded_tenants: SeededTenants
) -> None:
    headers = _headers(mock_oidc, seeded_tenants.tenant_a_id)
    for bad in (
        {"origin_namespace": "ZIP"},
        {"destination_namespace": ""},
        {"origin_code": "   "},
    ):
        res = client.post("/api/v1/inquiries", headers=headers, json={**_FULL_ROUTE, **bad})
        assert res.status_code == 422, bad

    created = client.post("/api/v1/inquiries", headers=headers, json=_FULL_ROUTE).json()
    patch = client.patch(
        f"/api/v1/inquiries/{created['id']}",
        headers=headers,
        json={
            "expected_version": created["version"],
            "correction_reason": "Wrong location type",
            "destination_namespace": "POSTCODE",
        },
    )
    assert patch.status_code == 422

    fixed = client.patch(
        f"/api/v1/inquiries/{created['id']}",
        headers=headers,
        json={
            "expected_version": created["version"],
            "correction_reason": "Airport code from shipper",
            "destination_code": "lax",
            "destination_namespace": "iata",
        },
    )
    assert fixed.status_code == 200, fixed.text
    latest = fixed.json()["revisions"][-1]
    assert (latest["destination_code"], latest["destination_namespace"]) == ("LAX", "IATA")


def test_missing_fields_match_the_pricing_gate(
    client: TestClient, mock_oidc: MockOIDCAdapter, seeded_tenants: SeededTenants
) -> None:
    """A route without a location type, or a weight without a unit, cannot be priced."""
    headers = _headers(mock_oidc, seeded_tenants.tenant_a_id)
    payload = {
        **_FULL_ROUTE,
        "origin_namespace": None,
        "destination_namespace": None,
        "weight_unit": None,
    }
    created = client.post("/api/v1/inquiries", headers=headers, json=payload).json()
    assert created["missing_fields"] == ["origin", "destination", "gross_weight"]

    confirm = client.post(
        f"/api/v1/inquiries/{created['id']}/confirm",
        headers=headers,
        json={"revision": 1, "expected_version": 1},
    )
    assert confirm.status_code == 200
    assert confirm.json()["status"] == "clarification"


def test_manual_entry_linked_to_email_is_guarded(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    headers = _headers(mock_oidc, seeded_tenants.tenant_a_id)

    blocked_id = _seed_email_row(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="Blocked RFQ",
        body="Origin CNSHA",
        scan_state="blocked",
    )
    blocked = client.post(
        "/api/v1/inquiries", headers=headers, json={**_FULL_ROUTE, "email_id": str(blocked_id)}
    )
    assert blocked.status_code == 422
    assert blocked.json()["code"] == "EMAIL_SCAN_BLOCKED"

    clean_id = _seed_email_row(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="Clean RFQ",
        body="Origin CNSHA",
    )
    first = client.post(
        "/api/v1/inquiries", headers=headers, json={**_FULL_ROUTE, "email_id": str(clean_id)}
    )
    assert first.status_code == 201
    second = client.post(
        "/api/v1/inquiries", headers=headers, json={**_FULL_ROUTE, "email_id": str(clean_id)}
    )
    assert second.status_code == 409
    assert second.json()["code"] == "INQUIRY_EXISTS_FOR_EMAIL"

    # Extraction after a manual entry returns the same inquiry, never a second one.
    extracted = client.post(f"/api/v1/emails/{clean_id}/extract", headers=headers)
    assert extracted.status_code in (200, 201)
    assert extracted.json()["id"] == first.json()["id"]

    other_tenant_email = _seed_email_row(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_b_id,
        subject="Beta RFQ",
        body="Origin CNSHA",
    )
    cross = client.post(
        "/api/v1/inquiries",
        headers=headers,
        json={**_FULL_ROUTE, "email_id": str(other_tenant_email)},
    )
    assert cross.status_code == 404
