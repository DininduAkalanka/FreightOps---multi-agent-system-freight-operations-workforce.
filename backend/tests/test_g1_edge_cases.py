"""G1 edge-case tests: verifier pointer tampering (TC-07/32) & shipment headers (TC-16)."""

from __future__ import annotations

import uuid

import pytest
from app.auth.mock_oidc import MockOIDCAdapter
from app.inquiries.schemas import FieldState
from app.inquiries.verifier import verify_and_sanitize_proposal
from fastapi.testclient import TestClient
from tests.conftest import SeededTenants


def _coord_headers(mock_oidc: MockOIDCAdapter, seeded: SeededTenants) -> dict[str, str]:
    tok = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Alpha Coordinator",
        mfa_verified=True,
    )
    return {
        "Authorization": f"Bearer {tok}",
        "X-Tenant-ID": str(seeded.tenant_a_id),
    }


def test_tc07_verifier_rejects_missing_and_forged_evidence_pointers() -> None:
    """Fields with missing, reversed, out-of-bounds, or forged offsets must become MISSING."""
    email_id = uuid.uuid4()
    subject = "Air RFQ SIN to LAX"
    body = "Please quote 350 kg electronics from CNSHA to USLAX."

    raw_payload = {
        "schema_version": "1.0",
        "classification": "rfq",
        "classification_reason": "Customer requests freight quote",
        "review_required": False,
        "fields": {
            "mode": {
                "value": "air",
                "state": "extracted",
                "evidence": [
                    {
                        "source_type": "email_subject",
                        "source_id": str(email_id),
                        "start_offset": 0,
                        "end_offset": 3,
                        "quote": "Air",
                    }
                ],
            },
            # Missing evidence array completely
            "origin": {"value": "CNSHA", "state": "extracted", "evidence": []},
            # Forged/out-of-bounds offset
            "destination": {
                "value": "USLAX",
                "state": "extracted",
                "evidence": [
                    {
                        "source_type": "email_body",
                        "source_id": str(email_id),
                        "start_offset": 0,
                        "end_offset": 9999,
                        "quote": "USLAX",
                    }
                ],
            },
            # Reversed offsets (start >= end)
            "gross_weight": {
                "value": 350,
                "unit": "kg",
                "state": "extracted",
                "evidence": [
                    {
                        "source_type": "email_body",
                        "source_id": str(email_id),
                        "start_offset": 20,
                        "end_offset": 10,
                        "quote": "350 kg",
                    }
                ],
            },
            # Mismatched quote string
            "commodity": {
                "value": "batteries",
                "state": "extracted",
                "evidence": [
                    {
                        "source_type": "email_body",
                        "source_id": str(email_id),
                        "start_offset": 20,
                        "end_offset": 31,
                        "quote": "batteries",
                    }
                ],
            },
        },
    }

    result = verify_and_sanitize_proposal(
        raw_payload, email_id=email_id, subject=subject, body_text=body
    )

    assert result.proposal.fields.mode.value == "air"
    assert result.proposal.fields.mode.state == FieldState.EXTRACTED

    # All ungrounded / forged fields must be stripped deterministically.
    for ungrounded in (
        result.proposal.fields.origin,
        result.proposal.fields.destination,
        result.proposal.fields.gross_weight,
        result.proposal.fields.commodity,
    ):
        assert ungrounded.value is None
        assert ungrounded.state == FieldState.MISSING

    assert result.repair_needed is True
    assert result.review_required is True
    assert "INVALID_EVIDENCE_POINTER:origin" in result.warnings
    assert "INVALID_EVIDENCE_POINTER:destination" in result.warnings
    assert "INVALID_EVIDENCE_POINTER:gross_weight" in result.warnings

    with pytest.raises(ValueError, match="SCHEMA_VALIDATION_ERROR"):
        verify_and_sanitize_proposal(
            {"classification": "rfq", "unexpected_extra_field": True},
            email_id=email_id,
            subject=subject,
            body_text=body,
        )


def test_tc16_shipments_list_filter_pagination_and_if_match_guards(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    """Verify shipment status filter, cursor pagination, 404, and If-Match validation."""
    headers = _coord_headers(mock_oidc, seeded_tenants)

    cust = client.post(
        "/api/v1/customers",
        headers=headers,
        json={
            "name": "Pacific Rim Synthetic",
            "external_ref": "PAC-G1-01",
            "contact_email": "ops@pacrim.example.invalid",
        },
    )
    assert cust.status_code == 201
    cust_id = cust.json()["id"]

    s1 = client.post(
        "/api/v1/shipments",
        headers=headers,
        json={
            "external_ref": "SHP-EDGE-1",
            "customer_id": cust_id,
            "origin_code": "SGSIN",
            "destination_code": "NLRTM",
            "mode": "ocean",
        },
    )
    assert s1.status_code == 201

    s2 = client.post(
        "/api/v1/shipments",
        headers=headers,
        json={
            "external_ref": "SHP-EDGE-2",
            "customer_id": cust_id,
            "origin_code": "CNSHA",
            "destination_code": "USLAX",
            "mode": "air",
        },
    )
    assert s2.status_code == 201

    # Single-item lookup & 404 on unknown shipment
    got = client.get(f"/api/v1/shipments/{s1.json()['id']}", headers=headers)
    assert got.status_code == 200
    assert got.json()["external_ref"] == "SHP-EDGE-1"
    assert client.get(f"/api/v1/shipments/{uuid.uuid4()}", headers=headers).status_code == 404

    # Filtered cursor pagination
    p1 = client.get(
        "/api/v1/shipments",
        headers=headers,
        params={"status": "planned", "limit": 1},
    )
    assert p1.status_code == 200
    b1 = p1.json()
    assert len(b1["items"]) == 1
    assert b1["has_more"] is True

    p2 = client.get(
        "/api/v1/shipments",
        headers=headers,
        params={"status": "planned", "limit": 1, "cursor": b1["next_cursor"]},
    )
    assert p2.status_code == 200
    assert p2.json()["items"][0]["id"] != b1["items"][0]["id"]

    # Malformed If-Match header -> 400 INVALID_IF_MATCH_HEADER
    bad_hdr = client.patch(
        f"/api/v1/shipments/{s1.json()['id']}",
        headers={**headers, "If-Match": '"not-a-version"'},
        json={"expected_version": 1, "status": "booked"},
    )
    assert bad_hdr.status_code == 400
    assert bad_hdr.json()["code"] == "INVALID_IF_MATCH_HEADER"

    # Conflicting If-Match vs expected_version -> 400 VERSION_HEADER_MISMATCH
    mismatch = client.patch(
        f"/api/v1/shipments/{s1.json()['id']}",
        headers={**headers, "If-Match": '"99"'},
        json={"expected_version": 1, "status": "booked"},
    )
    assert mismatch.status_code == 400
    assert mismatch.json()["code"] == "VERSION_HEADER_MISMATCH"
