"""FR-18/SEC-05: evidence a person supplies on an exception is bounded and kind-restricted."""

from __future__ import annotations

import uuid
from typing import Any

from app.auth.mock_oidc import MockOIDCAdapter
from app.exceptions.schemas import MAX_EVIDENCE_BYTES, SYSTEM_EXCEPTION_KINDS
from fastapi.testclient import TestClient
from tests.conftest import SeededTenants
from tests.test_exception_assignment import _headers


def _nested(levels: int) -> dict[str, Any]:
    value: dict[str, Any] = {"note": "x"}
    for _ in range(levels - 1):
        value = {"next": value}
    return value


def _create(client: TestClient, headers: dict[str, str], **changes: Any) -> Any:
    body = {
        "linked_type": "shipment",
        "linked_id": str(uuid.uuid4()),
        "kind": "manual_check",
        "summary": "Confirm the package count",
        **changes,
    }
    return client.post("/api/v1/exceptions", headers=headers, json=body)


def test_system_kinds_cannot_be_opened_by_a_person(
    client: TestClient, mock_oidc: MockOIDCAdapter, seeded_tenants: SeededTenants
) -> None:
    headers = _headers(mock_oidc, seeded_tenants.tenant_a_id)
    assert {
        "document_match_review",
        "document_mismatch",
        "invoice_currency_mismatch",
        "invoice_variance",
    } == SYSTEM_EXCEPTION_KINDS
    for kind in SYSTEM_EXCEPTION_KINDS:
        assert _create(client, headers, kind=kind).status_code == 422, kind
        assert _create(client, headers, kind=kind.upper()).status_code == 422, kind
    assert _create(client, headers, kind="damaged_cargo").status_code == 201


def test_evidence_size_and_depth_are_bounded_on_every_write(
    client: TestClient, mock_oidc: MockOIDCAdapter, seeded_tenants: SeededTenants
) -> None:
    headers = _headers(mock_oidc, seeded_tenants.tenant_a_id)
    too_big = {"note": "x" * MAX_EVIDENCE_BYTES}
    too_deep = _nested(7)

    assert _create(client, headers, evidence_json=too_big).status_code == 422
    assert _create(client, headers, evidence_json=too_deep).status_code == 422
    created = _create(client, headers, evidence_json=_nested(6))
    assert created.status_code == 201
    exc = created.json()

    url = f"/api/v1/exceptions/{exc['id']}"
    for bad in (too_big, too_deep):
        res = client.post(
            f"{url}/resolve",
            headers=headers,
            json={
                "resolution_reason": "Checked",
                "resolution_evidence": bad,
                "expected_version": 1,
            },
        )
        assert res.status_code == 422
    resolved = client.post(
        f"{url}/resolve",
        headers=headers,
        json={
            "resolution_reason": "Checked",
            "resolution_evidence": {"slip": "S-1"},
            "expected_version": 1,
        },
    )
    assert resolved.status_code == 200

    for bad in (too_big, too_deep):
        res = client.post(
            f"{url}/reopen",
            headers=headers,
            json={"reason": "New papers", "new_evidence": bad, "expected_version": 2},
        )
        assert res.status_code == 422
    reopened = client.post(
        f"{url}/reopen",
        headers=headers,
        json={"reason": "New papers", "new_evidence": {"doc_rev": 2}, "expected_version": 2},
    )
    assert reopened.status_code == 200
    # Refused writes left no trace in the history.
    assert [h["action"] for h in reopened.json()["history_json"]] == [
        "opened",
        "resolved",
        "reopened",
    ]
