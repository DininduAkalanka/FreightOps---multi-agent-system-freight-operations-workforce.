"""FR-09/FR-10/UC-03: real upload -> extract -> compare -> resolve flow.

Documents are created through the public upload API rather than seeded, so a status that the real
quarantine flow never produces cannot hide a broken step.
"""

from __future__ import annotations

import time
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


def _compare(client: TestClient, headers: dict[str, str], *ids: str, **extra: Any) -> Any:
    return client.post(
        "/api/v1/documents/compare", headers=headers, json={"document_ids": list(ids), **extra}
    )


def _shipment(client: TestClient, headers: dict[str, str], ref: str, destination: str) -> str:
    suffix = uuid.uuid4().hex[:8]
    customer = client.post(
        "/api/v1/customers",
        headers=headers,
        json={
            "name": f"Customer {suffix}",
            "external_ref": f"CUST-{suffix}",
            "contact_email": f"{suffix}@example.invalid",
        },
    )
    assert customer.status_code == 201
    res = client.post(
        "/api/v1/shipments",
        headers=headers,
        json={
            "customer_id": customer.json()["id"],
            "external_ref": ref,
            "mode": "ocean",
            "origin_code": "CNSHA",
            "destination_code": destination,
        },
    )
    assert res.status_code == 201
    return str(res.json()["id"])


def _link(client: TestClient, headers: dict[str, str], doc_id: str, shipment_id: str) -> Any:
    return client.post(
        f"/api/v1/documents/{doc_id}/link-shipment",
        headers=headers,
        json={"shipment_id": shipment_id},
    )


def test_repeating_a_comparison_does_not_duplicate_its_exception(
    client: TestClient, headers: dict[str, str]
) -> None:
    exc, invoice, packing = _open_mismatch(client, headers)

    again = _compare(client, headers, packing, invoice).json()
    assert again["exceptions_opened"] == []
    assert [e["id"] for e in again["exceptions_already_recorded"]] == [exc["id"]]

    # A recorded decision stands while the values are unchanged...
    assert _resolve(client, headers, exc, {"decision": "not_comparable"}).status_code == 200
    decided = _compare(client, headers, invoice, packing).json()
    assert decided["exceptions_opened"] == []
    assert decided["exceptions_already_recorded"][0]["state"] == "resolved"

    # ...but a changed value needs a new decision.
    assert _extract(client, headers, packing, "Gross Weight: 390 kg").status_code == 200
    changed = _compare(client, headers, invoice, packing).json()
    assert len(changed["exceptions_opened"]) == 1
    assert changed["exceptions_already_recorded"] == []


def test_a_manual_exception_cannot_suppress_a_detected_mismatch(
    client: TestClient, headers: dict[str, str]
) -> None:
    invoice = _upload(client, headers, "invoice.pdf")
    packing = _upload(client, headers, "packing.pdf")
    _extract(client, headers, invoice, "Gross Weight: 350 kg")
    _extract(client, headers, packing, "Gross Weight: 380 kg")
    # A person cannot open a mismatch with typed-in "document values"; only comparison can.
    for kind in ("document_mismatch", " Document_Mismatch ", "invoice_variance"):
        manual = client.post(
            "/api/v1/exceptions",
            headers=headers,
            json={
                "linked_type": "document",
                "linked_id": invoice,
                "kind": kind,
                "severity": "low",
                "summary": "Manually created",
                "evidence_json": {
                    "field_name": "gross_weight",
                    "values": {invoice: "350 kg", packing: "999 kg"},
                },
            },
        )
        assert manual.status_code == 422, kind
    opened = _compare(client, headers, invoice, packing).json()["exceptions_opened"]
    assert len(opened) == 1
    assert opened[0]["evidence_json"]["values"] == {invoice: "350 kg", packing: "380 kg"}


def test_comparison_rejects_repeated_documents_and_unknown_shipments(
    client: TestClient, headers: dict[str, str]
) -> None:
    _, invoice, packing = _open_mismatch(client, headers)
    assert _compare(client, headers, invoice, invoice).status_code == 422
    res = _compare(client, headers, invoice, packing, shipment_id=str(uuid.uuid4()))
    assert res.status_code == 404
    assert res.json()["code"] == "SHIPMENT_NOT_FOUND"


def test_unsafe_documents_cannot_be_linked_or_compared(
    client: TestClient, headers: dict[str, str], sqlite_engine: Engine
) -> None:
    _, invoice, packing = _open_mismatch(client, headers)
    shipment = _shipment(client, headers, "SHP-SAFE-1", "USLAX")
    with build_session_factory(sqlite_engine)() as db:
        row = db.scalar(select(Document).where(Document.id == uuid.UUID(packing)))
        assert row is not None
        row.parse_status = "deleted"
        db.commit()

    for res in (
        _link(client, headers, packing, shipment),
        _compare(client, headers, invoice, packing),
    ):
        assert res.status_code == 422
        assert res.json()["code"] == "DOCUMENT_NOT_SAFE"


def test_extracting_again_never_changes_a_confirmed_shipment_link(
    client: TestClient, headers: dict[str, str]
) -> None:
    confirmed = _shipment(client, headers, "SHP-KEEP-1", "USLAX")
    _shipment(client, headers, "SHP-OTHER-1", "USNYC")
    doc_id = _upload(client, headers, "bl.pdf")
    assert _link(client, headers, doc_id, confirmed).status_code == 200

    same = _extract(client, headers, doc_id, "Gross Weight: 350 kg").json()
    assert (same["shipment_id"], same["match_status"]) == (confirmed, "matched")

    # The reference and route fully match another shipment: ask a person, keep the link.
    text = "Ref: SHP-OTHER-1\nOrigin: CNSHA\nDestination: USNYC"
    other = _extract(client, headers, doc_id, text).json()
    assert (other["shipment_id"], other["match_status"]) == (confirmed, "review_required")
    assert [e["kind"] for e in other["exceptions_opened"]] == ["document_match_review"]

    repeated = _extract(client, headers, doc_id, text).json()
    assert repeated["match_status"] == "review_required"
    assert repeated["exceptions_opened"] == []


@pytest.mark.parametrize(
    ("text", "field", "expected"),
    [
        ("Ref: SHP-1001", "external_ref", "SHP-1001"),
        ("Shipment Ref: SHP-1001", "external_ref", "SHP-1001"),
        ("Reference: SHP-1001", "external_ref", "SHP-1001"),
        ("Please refer to the attachment", "external_ref", None),
        ("12 cartons", "package_count", 12),
        ("1,200 cartons", "package_count", None),
        ("Total: USD 1200.50", "total_amount", "1200.5"),
        ("Total: USD 1200.50.", "total_amount", "1200.5"),
        ("Total: USD 1,200.50", "total_amount", None),
        ("Ref" + " " * 40 + "SHP-1001", "external_ref", "SHP-1001"),
        # Numbers too long for their database column are not read at all.
        ("1234567890 cartons", "package_count", None),
        ("Gross Weight: 1234567890 kg", "gross_weight", None),
        ("Total: USD 1234567890123", "total_amount", None),
    ],
)
def test_values_are_never_read_from_part_of_a_word_or_number(
    text: str, field: str, expected: str | int | None
) -> None:
    value = _extract_fields_with_evidence(text)[field]
    if field == "total_amount" and value is not None:
        value = format(value.normalize(), "f")
    assert value == expected


@pytest.mark.parametrize(
    "text",
    [
        *(word + " " * 40_000 + "!" for word in ("ref", "origin", "destination", "gross", "net")),
        "total" + " " * 40_000 + "!",
        "total USD " + "9" * 40_000 + ",9",
        "9" * 40_000,
        "9" + " " * 40_000 + "!",
        ("total" + " " * 100) * 1_900,
    ],
    ids=lambda text: f"{text[:11].strip()}-{len(text)}",
)
def test_hostile_text_cannot_stall_extraction(text: str) -> None:
    started = time.perf_counter()
    _extract_fields_with_evidence(text)
    # Milliseconds when matching is linear; the unbounded patterns took tens of seconds.
    assert time.perf_counter() - started < 3
