"""TC-09, TC-10 & TC-17 tests: document match review, gross/net semantics, exception history."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from app.audit.models import AuditEvent
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.database import build_session_factory
from app.documents.models import Document, StoredObject
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants


def _seed_doc(
    engine: Engine,
    *,
    tenant_id: uuid.UUID,
    filename: str,
    parse_status: str = "ready_for_extraction",
) -> uuid.UUID:
    sf = build_session_factory(engine)
    obj_id = uuid.uuid4()
    doc_id = uuid.uuid4()
    now = datetime.now(tz=UTC)
    with sf() as db:
        db.add(
            StoredObject(
                tenant_id=tenant_id,
                id=obj_id,
                object_key=f"tenants/{tenant_id}/docs/{obj_id}.pdf",
                sha256="d" * 64,
                size_bytes=512,
                declared_mime="application/pdf",
                detected_mime="application/pdf",
                scan_state="blocked" if parse_status == "blocked" else "clean",
                retention_deadline=now + timedelta(days=30),
            )
        )
        db.flush()
        db.add(
            Document(
                tenant_id=tenant_id,
                id=doc_id,
                object_id=obj_id,
                filename=filename,
                doc_type="unknown",
                parse_status=parse_status,
            )
        )
        db.commit()
    return doc_id


def test_tc09_ambiguous_match_and_missing_corroboration_require_review(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    coord_token = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Coord",
        mfa_verified=True,
    )
    headers = {
        "Authorization": f"Bearer {coord_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }

    cust = client.post(
        "/api/v1/customers",
        headers=headers,
        json={
            "name": "Alpha Customer",
            "external_ref": "CUST-M6-1",
            "contact_email": "buyer@alpha-cust.example.invalid",
        },
    ).json()

    # Two shipments share external_ref -> ambiguous match must NOT auto-link
    s1 = client.post(
        "/api/v1/shipments",
        headers=headers,
        json={
            "customer_id": cust["id"],
            "external_ref": "SHP-DUP-100",
            "mode": "ocean",
            "origin_code": "CNSHA",
            "destination_code": "USLAX",
        },
    ).json()
    client.post(
        "/api/v1/shipments",
        headers=headers,
        json={
            "customer_id": cust["id"],
            "external_ref": "SHP-DUP-100",
            "mode": "ocean",
            "origin_code": "CNSHA",
            "destination_code": "USNYC",
        },
    )

    doc_ambig = _seed_doc(
        sqlite_engine, tenant_id=seeded_tenants.tenant_a_id, filename="bl-dup.pdf"
    )
    ext_res = client.post(
        f"/api/v1/documents/{doc_ambig}/extract",
        headers=headers,
        json={
            "doc_type": "bill_of_lading",
            "text_content": (
                "Bill of Lading Ref: SHP-DUP-100\n"
                "Origin: CNSHA Destination: USLAX\n"
                "Gross Weight: 350 kg"
            ),
        },
    )
    assert ext_res.status_code == 200
    data = ext_res.json()
    assert data["match_status"] == "review_required"
    assert data["shipment_id"] is None
    assert len(data["exceptions_opened"]) == 1
    assert data["exceptions_opened"][0]["kind"] == "document_match_review"

    # Explicit manual confirmation links cleanly
    link_res = client.post(
        f"/api/v1/documents/{doc_ambig}/link-shipment",
        headers=headers,
        json={"shipment_id": s1["id"]},
    )
    assert link_res.status_code == 200
    assert link_res.json()["shipment_id"] == s1["id"]
    assert link_res.json()["match_status"] == "matched"

    # Blocked/unsafe document cannot reach parser
    blocked_doc = _seed_doc(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        filename="evil.pdf",
        parse_status="blocked",
    )
    blk_res = client.post(
        f"/api/v1/documents/{blocked_doc}/extract",
        headers=headers,
        json={"text_content": "Ref: SHP-DUP-100"},
    )
    assert blk_res.status_code == 422
    assert blk_res.json()["code"] == "DOCUMENT_NOT_SAFE"


def test_tc10_tc17_cross_doc_gross_net_semantics_and_exception_lifecycle(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    coord_token = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Coord",
        mfa_verified=True,
    )
    headers = {
        "Authorization": f"Bearer {coord_token}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }

    doc_inv = _seed_doc(
        sqlite_engine, tenant_id=seeded_tenants.tenant_a_id, filename="invoice.pdf"
    )
    doc_pkl = _seed_doc(
        sqlite_engine, tenant_id=seeded_tenants.tenant_a_id, filename="packing.pdf"
    )

    assert (
        client.post(
            f"/api/v1/documents/{doc_inv}/extract",
            headers=headers,
            json={
                "doc_type": "commercial_invoice",
                "text_content": (
                    "Commercial Invoice #101\nGross Weight: 350 kg\nNet Weight: 330 kg\n10 cartons"
                ),
            },
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/documents/{doc_pkl}/extract",
            headers=headers,
            json={
                "doc_type": "packing_list",
                "text_content": (
                    "Packing List\nGross Weight: 380 kg\nNet Weight: 330 kg\n10 cartons"
                ),
            },
        ).status_code
        == 200
    )

    cmp_res = client.post(
        "/api/v1/documents/compare",
        headers=headers,
        json={"document_ids": [str(doc_inv), str(doc_pkl)]},
    )
    assert cmp_res.status_code == 200
    cmp_data = cmp_res.json()
    assert "net_weight" in cmp_data["matched_fields"]
    assert "package_count" in cmp_data["matched_fields"]
    assert len(cmp_data["mismatches"]) == 1
    assert cmp_data["mismatches"][0]["field_name"] == "gross_weight"
    exc = cmp_data["exceptions_opened"][0]
    exc_id = exc["id"]

    # TC-17: assign -> resolve -> reopen preserving complete transition history
    asg = client.post(
        f"/api/v1/exceptions/{exc_id}/assign",
        headers=headers,
        json={
            "assigned_to_user_id": str(seeded_tenants.coord_a_user_id),
            "expected_version": 1,
        },
    )
    assert asg.status_code == 200
    assert asg.json()["version"] == 2

    res_exc = client.post(
        f"/api/v1/exceptions/{exc_id}/resolve",
        headers=headers,
        json={
            "resolution_reason": "Warehouse scale slip confirmed 380 kg actual gross",
            "resolution_evidence": {"slip_id": "SCALE-99"},
            "expected_version": 2,
        },
    )
    assert res_exc.status_code == 200
    assert res_exc.json()["state"] == "resolved"

    reopen = client.post(
        f"/api/v1/exceptions/{exc_id}/reopen",
        headers=headers,
        json={
            "reason": "Revised packing list submitted by shipper",
            "new_evidence": {"doc_rev": 2},
            "expected_version": 3,
        },
    )
    assert reopen.status_code == 200
    rep_data = reopen.json()
    assert rep_data["state"] == "reopened"
    assert [h["action"] for h in rep_data["history_json"]] == [
        "opened",
        "assigned",
        "resolved",
        "reopened",
    ]

    # Verify audit records exist
    sf = build_session_factory(sqlite_engine)
    with sf() as db:
        actions = list(
            db.scalars(
                select(AuditEvent.action).where(AuditEvent.tenant_id == seeded_tenants.tenant_a_id)
            ).all()
        )
        assert "exception.opened" in actions
        assert "exception.assigned" in actions
        assert "exception.resolved" in actions
        assert "exception.reopened" in actions
