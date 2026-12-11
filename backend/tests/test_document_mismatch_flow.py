"""FR-09/FR-10/UC-03: real upload -> extract -> compare -> resolve flow.

Documents are created through the public upload API rather than seeded, so a status that the real
quarantine flow never produces cannot hide a broken step.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.database import build_session_factory
from app.documents.extraction import _extract_fields_with_evidence
from app.documents.models import Document, StoredObject
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants

_PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF"


@pytest.fixture
def headers(mock_oidc: MockOIDCAdapter, seeded_tenants: SeededTenants) -> dict[str, str]:
    token = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Alpha Coordinator",
        mfa_verified=True,
    )
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": str(seeded_tenants.tenant_a_id)}


def _register(client: TestClient, headers: dict[str, str], filename: str) -> tuple[str, str]:
    res = client.post(
        "/api/v1/documents",
        headers=headers,
        json={
            "filename": filename,
            "declared_mime": "application/pdf",
            "expected_bytes": len(_PDF),
        },
    )
    assert res.status_code == 201
    return res.json()["document_id"], res.json()["upload_token"]


def _complete(
    client: TestClient, headers: dict[str, str], doc_id: str, token: str, data: bytes
) -> int:
    return client.post(
        f"/api/v1/documents/{doc_id}/complete",
        headers={**headers, "X-Upload-Token": token},
        files={"file": ("doc.pdf", data, "application/pdf")},
    ).status_code


def _upload(client: TestClient, headers: dict[str, str], filename: str) -> str:
    doc_id, token = _register(client, headers, filename)
    assert _complete(client, headers, doc_id, token, _PDF) == 200
    return doc_id


def _extract(client: TestClient, headers: dict[str, str], doc_id: str, text: str) -> Any:
    return client.post(
        f"/api/v1/documents/{doc_id}/extract", headers=headers, json={"text_content": text}
    )


def _open_mismatch(client: TestClient, headers: dict[str, str]) -> tuple[dict[str, Any], str, str]:
    invoice = _upload(client, headers, "invoice.pdf")
    packing = _upload(client, headers, "packing.pdf")
    assert (
        _extract(client, headers, invoice, "Invoice # 1\nGross Weight: 350 kg").status_code == 200
    )
    assert (
        _extract(client, headers, packing, "Packing List\nGross Weight: 380 kg").status_code == 200
    )
    res = client.post(
        "/api/v1/documents/compare", headers=headers, json={"document_ids": [invoice, packing]}
    )
    assert res.status_code == 200
    (exc,) = res.json()["exceptions_opened"]
    return exc, invoice, packing


def _resolve(
    client: TestClient, headers: dict[str, str], exc: dict[str, Any], evidence: dict[str, Any]
) -> Any:
    return client.post(
        f"/api/v1/exceptions/{exc['id']}/resolve",
        headers=headers,
        json={
            "resolution_reason": "Checked against the scale slip",
            "resolution_evidence": evidence,
            "expected_version": exc["version"],
        },
    )


def test_uploaded_document_that_passed_its_scan_can_be_extracted(
    client: TestClient, headers: dict[str, str]
) -> None:
    doc_id = _upload(client, headers, "packing.pdf")
    res = _extract(client, headers, doc_id, "Packing List\nGross Weight: 380 kg")
    assert res.status_code == 200
    assert res.json()["doc_type"] == "packing_list"
    assert res.json()["gross_weight"] == "380"


def test_documents_without_a_passed_scan_are_never_extracted(
    client: TestClient,
    headers: dict[str, str],
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    registered, _ = _register(client, headers, "never-uploaded.pdf")

    blocked, token = _register(client, headers, "blocked.pdf")
    assert _complete(client, headers, blocked, token, b"MZ not a pdf") == 422

    deleted = _upload(client, headers, "deleted.pdf")
    rescanned = _upload(client, headers, "rescanned.pdf")
    with build_session_factory(sqlite_engine)() as db:
        row = db.scalar(
            select(Document).where(
                Document.tenant_id == seeded_tenants.tenant_a_id,
                Document.id == uuid.UUID(deleted),
            )
        )
        assert row is not None
        row.parse_status = "deleted"
        # The object's own scan verdict decides, even if the document status looks ready.
        obj = db.scalar(
            select(StoredObject)
            .join(Document, Document.object_id == StoredObject.id)
            .where(Document.id == uuid.UUID(rescanned))
        )
        assert obj is not None
        obj.scan_state = "blocked"
        db.commit()

    for doc_id in (registered, blocked, deleted, rescanned):
        res = _extract(client, headers, doc_id, "Packing List\nGross Weight: 380 kg")
        assert res.status_code == 422
        assert res.json()["code"] == "DOCUMENT_NOT_SAFE"


@pytest.mark.parametrize(
    ("text", "gross", "net", "unit"),
    [
        ("Gross Weight: 350 kg\nNet Weight: 330 kg", "350", "330", "kg"),
        ("Gross Weight: 800 lbs\nNet Weight: 700 lbs", "800", "700", "lbs"),
        ("Net Weight: 330.55 kg", None, "330.55", "kg"),
        # Different units on one document: both are stored in kilograms.
        ("Gross Weight: 1000 lbs\nNet Weight: 330.55 kg", "453.5924", "330.55", "kg"),
        ("Gross Weight: 12 mt\nNet Weight: 330.55 kg", "12000", "330.55", "kg"),
    ],
)
def test_gross_and_net_weight_keep_their_own_units(
    text: str, gross: str | None, net: str | None, unit: str
) -> None:
    fields = _extract_fields_with_evidence(text)

    def shown(name: str) -> str | None:
        value = fields[name]
        return None if value is None else format(value.normalize(), "f")

    assert (shown("gross_weight"), shown("net_weight"), fields["weight_unit"]) == (gross, net, unit)


def test_confirming_a_value_records_the_servers_own_evidence(
    client: TestClient, headers: dict[str, str]
) -> None:
    exc, _, packing = _open_mismatch(client, headers)
    res = _resolve(client, headers, exc, {"decision": "confirm_value", "document_id": packing})
    assert res.status_code == 200
    body = res.json()
    assert body["state"] == "resolved"
    assert body["evidence_json"] == exc["evidence_json"]
    assert body["history_json"][-1]["evidence"] == {
        "decision": "confirm_value",
        "field_name": "gross_weight",
        "document_id": packing,
        "value": "380 kg",
    }


def test_a_mismatch_can_be_marked_not_comparable(
    client: TestClient, headers: dict[str, str]
) -> None:
    exc, _, _ = _open_mismatch(client, headers)
    res = _resolve(client, headers, exc, {"decision": "not_comparable"})
    assert res.status_code == 200
    assert res.json()["history_json"][-1]["evidence"] == {
        "decision": "not_comparable",
        "field_name": "gross_weight",
    }


def test_invalid_mismatch_decisions_are_rejected_without_changing_the_exception(
    client: TestClient, headers: dict[str, str]
) -> None:
    exc, _, packing = _open_mismatch(client, headers)
    for evidence in (
        {"decision": "confirm_value"},
        {"decision": "confirm_value", "document_id": str(uuid.uuid4())},
        {"decision": "confirm_value", "document_id": [packing]},
        {"decision": "confirm_value", "document_id": packing, "value": "999 kg"},
        {"decision": "not_comparable", "value": "999 kg"},
        {"decision": "approve_everything"},
        {"decision": None},
    ):
        res = _resolve(client, headers, exc, evidence)
        assert res.status_code == 422, evidence
        assert res.json()["code"] == "INVALID_RESOLUTION_EVIDENCE"

    current = client.get(f"/api/v1/exceptions/{exc['id']}", headers=headers).json()
    assert current["state"] == "open"
    assert current["version"] == exc["version"]
