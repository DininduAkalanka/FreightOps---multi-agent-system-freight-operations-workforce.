"""SEC-05 / api-contract: create requests accept Idempotency-Key, so a retry acts once.

The same key and body return the first result without a second record; the same key with a
different body is refused; a failed request stores nothing; keys are bounded.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.idempotency import IdempotencyRecord
from app.customers.models import Customer
from app.exceptions.models import ExceptionRecord
from app.inquiries.models import Inquiry
from app.privacy.service import _apply_tombstone_scrub
from app.shipments.models import Shipment
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from tests.conftest import SeededTenants

_INQUIRY: dict[str, Any] = {
    "mode": "ocean",
    "origin_code": "CNSHA",
    "origin_namespace": "UNLOCODE",
    "destination_code": "USLAX",
    "destination_namespace": "UNLOCODE",
    "gross_weight": "1200",
    "weight_unit": "kg",
}


def _headers(
    mock_oidc: MockOIDCAdapter, tenant_id: uuid.UUID, *, admin: bool = False, **extra: str
) -> dict[str, str]:
    token = mock_oidc.issue_mock_token(
        subject="sub-admin-a" if admin else "sub-coord-a",
        email="admin@alpha.example.invalid" if admin else "coord@alpha.example.invalid",
        display_name="Alpha Admin" if admin else "Alpha Coordinator",
        mfa_verified=True,
    )
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": str(tenant_id), **extra}


def _count(engine: Engine, model: Any) -> int:
    with Session(engine) as db:
        return db.scalar(select(func.count()).select_from(model)) or 0


def _customer(client: TestClient, headers: dict[str, str]) -> str:
    res = client.post(
        "/api/v1/customers",
        headers=headers,
        json={
            "name": "Idempotent Shipper",
            "external_ref": f"IDEM-{uuid.uuid4().hex[:8]}",
            "contact_email": "ops@shipper.example.invalid",
        },
    )
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def _shipment(client: TestClient, headers: dict[str, str]) -> str:
    res = client.post(
        "/api/v1/shipments",
        headers=headers,
        json={
            "customer_id": _customer(client, headers),
            "external_ref": f"SHP-{uuid.uuid4().hex[:8]}",
            "mode": "air",
            "origin_code": "FRA",
            "destination_code": "ORD",
        },
    )
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


# Each case: the route, the record it creates, and a body maker (a fresh body per call).
_Case = tuple[str, Any, Callable[[TestClient, dict[str, str]], dict[str, Any]]]
_CASES: dict[str, _Case] = {
    "inquiry": ("/api/v1/inquiries", Inquiry, lambda c, h: dict(_INQUIRY)),
    "customer": (
        "/api/v1/customers",
        Customer,
        lambda c, h: {
            "name": "Retry Shipper",
            "external_ref": "RETRY-CUST-1",
            "contact_email": "ops@shipper.example.invalid",
        },
    ),
    "shipment": (
        "/api/v1/shipments",
        Shipment,
        lambda c, h: {
            "customer_id": _customer(c, h),
            "external_ref": "RETRY-SHP-1",
            "mode": "ocean",
            "origin_code": "CNSHA",
            "destination_code": "USLAX",
        },
    ),
    "exception": (
        "/api/v1/exceptions",
        ExceptionRecord,
        lambda c, h: {
            "linked_type": "shipment",
            "linked_id": _shipment(c, h),
            "kind": "late_pickup",
            "summary": "Pickup missed the agreed window",
        },
    ),
}


@pytest.mark.parametrize("case", sorted(_CASES))
def test_retry_with_the_same_key_acts_once(
    case: str,
    client: TestClient,
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    path, model, make_body = _CASES[case]
    headers = _headers(mock_oidc, seeded_tenants.tenant_a_id)
    body = make_body(client, headers)
    before = _count(sqlite_engine, model)
    keyed = {**headers, "Idempotency-Key": f"retry-{case}-1"}

    first = client.post(path, headers=keyed, json=body)
    again = client.post(path, headers=keyed, json=body)

    assert first.status_code == 201, first.text
    assert again.status_code == 201, again.text
    # The retry returns the same record, read as it is now.
    assert again.json()["id"] == first.json()["id"]
    assert _count(sqlite_engine, model) == before + 1

    # The same key with a different body is a mistake and is refused, not applied.
    changed = (
        {**body, "external_ref": "OTHER-REF"}
        if "external_ref" in body
        else {
            **body,
            **({"gross_weight": "999"} if case == "inquiry" else {"summary": "Another summary"}),
        }
    )
    conflict = client.post(path, headers=keyed, json=changed)
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["code"] == "IDEMPOTENCY_CONFLICT"
    assert _count(sqlite_engine, model) == before + 1


def test_without_a_key_each_request_still_creates(
    client: TestClient,
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    headers = _headers(mock_oidc, seeded_tenants.tenant_a_id)
    before = _count(sqlite_engine, Inquiry)
    for _ in range(2):
        assert client.post("/api/v1/inquiries", headers=headers, json=_INQUIRY).status_code == 201
    assert _count(sqlite_engine, Inquiry) == before + 2


def test_a_failed_request_stores_nothing_for_its_key(
    client: TestClient,
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    headers = _headers(mock_oidc, seeded_tenants.tenant_a_id, **{"Idempotency-Key": "fail-1"})
    body = {
        "customer_id": str(uuid.uuid4()),
        "external_ref": "NO-CUSTOMER",
        "mode": "air",
        "origin_code": "FRA",
        "destination_code": "ORD",
    }
    first = client.post("/api/v1/shipments", headers=headers, json=body)
    assert 400 <= first.status_code < 500, first.text
    # Nothing was kept for the key, so the same request fails the same way, not as "in progress".
    again = client.post("/api/v1/shipments", headers=headers, json=body)
    assert again.status_code == first.status_code
    assert again.json()["code"] == first.json()["code"]
    assert _count(sqlite_engine, IdempotencyRecord) == 0


def test_keys_are_scoped_to_the_person_and_route(
    client: TestClient,
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    headers = _headers(mock_oidc, seeded_tenants.tenant_a_id, **{"Idempotency-Key": "shared-1"})
    inquiry = client.post("/api/v1/inquiries", headers=headers, json=_INQUIRY)
    customer = client.post(
        "/api/v1/customers",
        headers=headers,
        json={
            "name": "Scoped Shipper",
            "external_ref": "SCOPED-1",
            "contact_email": "ops@shipper.example.invalid",
        },
    )
    assert inquiry.status_code == 201, inquiry.text
    assert customer.status_code == 201, customer.text


_KEYED_ROUTES = (
    "/api/v1/inquiries",
    "/api/v1/customers",
    "/api/v1/shipments",
    "/api/v1/exceptions",
    "/api/v1/quotes",
    "/api/v1/memberships/invitations",
)


@pytest.mark.parametrize("path", _KEYED_ROUTES)
@pytest.mark.parametrize("key", ["k" * 129, "has space", "semi;colon", "ünicode"])
def test_keys_are_bounded_and_plain(
    path: str,
    key: str,
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    headers = _headers(mock_oidc, seeded_tenants.tenant_a_id, admin="invitations" in path)
    # httpx sends header values as ASCII or Latin-1 bytes; encode the non-ASCII case explicitly.
    raw_headers = [(k.encode(), v.encode()) for k, v in headers.items()]
    raw_headers.append((b"Idempotency-Key", key.encode("utf-8")))
    res = client.post(path, headers=raw_headers, json={})
    assert res.status_code == 422, res.text
    assert "Idempotency-Key" in res.text or "idempotency" in res.text.lower()


@pytest.mark.parametrize("case", sorted(_CASES))
def test_a_kept_key_stores_no_copy_of_the_record(
    case: str,
    client: TestClient,
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    path, _, make_body = _CASES[case]
    headers = _headers(mock_oidc, seeded_tenants.tenant_a_id)
    created = client.post(
        path,
        headers={**headers, "Idempotency-Key": f"copy-{case}"},
        json=make_body(client, headers),
    )
    assert created.status_code == 201, created.text
    with Session(sqlite_engine) as db:
        bodies = list(db.scalars(select(IdempotencyRecord.response_body)))
    # Only the new record's ID is kept for the key: no names, contacts or other content.
    assert bodies == [{"id": created.json()["id"]}]


def test_a_retry_after_privacy_deletion_returns_the_redacted_record(
    client: TestClient,
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    headers = {
        **_headers(mock_oidc, seeded_tenants.tenant_a_id),
        "Idempotency-Key": "deleted-customer",
    }
    body = {
        "name": "Private Shipper Ltd",
        "external_ref": "PRIVATE-1",
        "contact_email": "private.person@shipper.example.invalid",
        "contact_name": "Private Person",
    }
    created = client.post("/api/v1/customers", headers=headers, json=body)
    assert created.status_code == 201, created.text
    with Session(sqlite_engine) as db:
        assert _apply_tombstone_scrub(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            target_table="customers",
            target_id=uuid.UUID(created.json()["id"]),
        )
        db.commit()

    retried = client.post("/api/v1/customers", headers=headers, json=body)

    assert retried.status_code == 201, retried.text
    assert retried.json()["id"] == created.json()["id"]
    assert "Private Shipper" not in retried.text
    assert "private.person" not in retried.text
    assert "Private Person" not in retried.text
    assert retried.json()["name"] == "[REDACTED]"
    assert retried.json()["contact_email"] == "deleted@redacted.invalid"


_ADMIN_CREATES = {
    "invitation": (
        "/api/v1/memberships/invitations",
        {"email": "Kept.Invitee@alpha.example.invalid", "role": "coordinator"},
    ),
    "alias": (
        "/api/v1/inbound-aliases",
        {
            "alias_address": "kept-alias@alpha.example.invalid",
            "provider": "mock_forwarding",
            "provider_account_binding": "acct-kept",
        },
    ),
}


@pytest.mark.parametrize("case", sorted(_ADMIN_CREATES))
def test_admin_creates_keep_only_the_id_and_retry_returns_it(
    case: str,
    client: TestClient,
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    path, body = _ADMIN_CREATES[case]
    headers = {
        **_headers(mock_oidc, seeded_tenants.tenant_a_id, admin=True),
        "Idempotency-Key": f"admin-{case}",
    }
    first = client.post(path, headers=headers, json=body)
    again = client.post(path, headers=headers, json=body)
    assert first.status_code == 201, first.text
    assert again.status_code == 201, again.text
    assert again.json()["id"] == first.json()["id"]
    with Session(sqlite_engine) as db:
        kept = list(db.scalars(select(IdempotencyRecord.response_body)))
    # No invited person's email address or alias address is copied into the key ledger.
    assert kept == [{"id": first.json()["id"]}]


def test_a_retried_invitation_shows_its_current_status(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    path, body = _ADMIN_CREATES["invitation"]
    headers = {
        **_headers(mock_oidc, seeded_tenants.tenant_a_id, admin=True),
        "Idempotency-Key": "admin-cancelled",
    }
    created = client.post(path, headers=headers, json=body)
    assert created.status_code == 201, created.text
    cancelled = client.delete(f"{path}/{created.json()['id']}", headers=headers)
    assert cancelled.status_code in (200, 204), cancelled.text
    again = client.post(path, headers=headers, json=body)
    assert again.status_code == 201, again.text
    # The retry shows the invitation as it is now, not as it was first answered.
    assert again.json()["status"] == "revoked"
