"""TC-05, TC-16 & TC-35 G1 hardening tests: headers, XSS/SSRF, cursor tamper, and abuse guards."""

from __future__ import annotations

import uuid

from app.auth.mock_oidc import MockOIDCAdapter
from app.core.database import build_session_factory
from app.documents.security import inspect_and_scan_bytes, scrub_email_html
from app.workflows.models import Job
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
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


def test_tc35_security_headers_cache_control_cors_and_xss_ssrf_scrubbing(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    headers = _coord_headers(mock_oidc, seeded_tenants)

    health_res = client.get("/healthz")
    assert health_res.status_code == 200
    assert health_res.headers["X-Content-Type-Options"] == "nosniff"
    assert health_res.headers["X-Frame-Options"] == "DENY"
    assert health_res.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert health_res.headers["Permissions-Policy"] == (
        "camera=(), microphone=(), geolocation=()"
    )

    api_res = client.get("/api/v1/customers", headers=headers)
    assert api_res.status_code == 200
    assert api_res.headers["Cache-Control"] == "no-store"

    # Untrusted external Origin must not receive Access-Control-Allow-Origin.
    evil_cors = client.get(
        "/api/v1/customers",
        headers={**headers, "Origin": "https://attacker.example.invalid"},
    )
    assert evil_cors.status_code == 200
    assert "access-control-allow-origin" not in {
        k.lower(): v for k, v in evil_cors.headers.items()
    }

    # Stored email HTML XSS + SSRF metadata probe must be stripped safely.
    dirty_html = (
        "<html><body><script>alert('xss')</script>"
        "<img src=\"http://169.254.169.254/latest/meta-data/\" onerror=\"fetch('evil')\">"
        "<a href=\"javascript:alert(1)\">Quote PDF</a>"
        " Fetch https://169.254.169.254/secret and"
        " Need air quote for 220 kg SIN to LAX.</body></html>"
    )
    scrubbed = scrub_email_html(dirty_html)
    assert "<script" not in scrubbed.lower()
    assert "169.254.169.254" not in scrubbed
    assert "javascript:" not in scrubbed.lower()
    assert "[URL_REMOVED]" in scrubbed
    assert "Need air quote for 220 kg SIN to LAX." in scrubbed

    # Tampered pagination cursor rejected cleanly.
    bad_cursor = client.get(
        "/api/v1/customers",
        headers=headers,
        params={"cursor": "tampered.cursor.value"},
    )
    assert bad_cursor.status_code in {400, 422}


def test_tc05_and_tc16_mime_spoofing_customer_pagination_and_shipment_transitions(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    sqlite_engine: Engine,
) -> None:
    headers = _coord_headers(mock_oidc, seeded_tenants)

    # Disguised binary & HTML payloads must fail quarantine scan deterministically.
    elf_verdict = inspect_and_scan_bytes(
        b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 64,
        filename="invoice.pdf",
        declared_mime="application/pdf",
        max_bytes=1024 * 1024,
    )
    assert not elf_verdict.passed
    assert elf_verdict.detected_mime == "application/x-executable"
    assert elf_verdict.reason_code == "UNSUPPORTED_OR_UNSAFE_MIME"

    zip_verdict = inspect_and_scan_bytes(
        b"PK\x03\x04\x14\x00\x00\x00" + b"payload",
        filename="photo.png",
        declared_mime="image/png",
        max_bytes=1024 * 1024,
    )
    assert not zip_verdict.passed

    html_verdict = inspect_and_scan_bytes(
        b"<!DOCTYPE html><html><script>alert(1)</script></html>",
        filename="rates.csv",
        declared_mime="text/csv",
        max_bytes=1024 * 1024,
    )
    assert not html_verdict.passed

    # Customer creation, duplicate external_ref 409, 404 lookup, and cursor pagination.
    c1 = client.post(
        "/api/v1/customers",
        headers=headers,
        json={
            "name": "Apex Cargo Synthetic",
            "external_ref": "G1-CUST-1",
            "contact_email": "ops1@apex.example.invalid",
            "contact_name": "Ops One",
        },
    )
    assert c1.status_code == 201

    dup = client.post(
        "/api/v1/customers",
        headers=headers,
        json={
            "name": "Apex Duplicate",
            "external_ref": "G1-CUST-1",
            "contact_email": "ops2@apex.example.invalid",
        },
    )
    assert dup.status_code == 409
    assert dup.json()["code"] == "CUSTOMER_EXT_REF_EXISTS"

    c2 = client.post(
        "/api/v1/customers",
        headers=headers,
        json={
            "name": "Boreal Freight Synthetic",
            "external_ref": "G1-CUST-2",
            "contact_email": "ops@boreal.example.invalid",
        },
    )
    assert c2.status_code == 201

    missing = client.get(f"/api/v1/customers/{uuid.uuid4()}", headers=headers)
    assert missing.status_code == 404

    page1 = client.get("/api/v1/customers", headers=headers, params={"limit": 1})
    assert page1.status_code == 200
    body1 = page1.json()
    assert len(body1["items"]) == 1
    assert body1["has_more"] is True
    assert body1["next_cursor"]

    page2 = client.get(
        "/api/v1/customers",
        headers=headers,
        params={"limit": 1, "cursor": body1["next_cursor"]},
    )
    assert page2.status_code == 200
    assert page2.json()["items"][0]["id"] != body1["items"][0]["id"]

    # Manual shipment invalid transition (422) and cancellation reason check.
    ship = client.post(
        "/api/v1/shipments",
        headers=headers,
        json={
            "external_ref": "SHP-G1-001",
            "customer_id": c1.json()["id"],
            "origin_code": "CNSHA",
            "destination_code": "USLAX",
            "mode": "ocean",
        },
    )
    assert ship.status_code == 201
    ship_id = ship.json()["id"]

    bad_transition = client.patch(
        f"/api/v1/shipments/{ship_id}",
        headers={**headers, "If-Match": '"1"'},
        json={"expected_version": 1, "status": "delivered"},
    )
    assert bad_transition.status_code == 422
    assert bad_transition.json()["code"] == "INVALID_SHIPMENT_TRANSITION"

    missing_reason = client.patch(
        f"/api/v1/shipments/{ship_id}",
        headers={**headers, "If-Match": '"1"'},
        json={"expected_version": 1, "status": "cancelled"},
    )
    assert missing_reason.status_code == 422
    assert missing_reason.json()["code"] == "CANCELLATION_REASON_REQUIRED"

    with build_session_factory(sqlite_engine)() as db:
        assert db.scalar(select(func.count()).select_from(Job)) == 0


def test_tc34_cyclonedx_sbom_matches_manifests() -> None:
    """Committed CycloneDX 1.5 SBOM must stay in sync with pinned dependencies."""
    import json
    import sys
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[2]
    scripts_dir = repo_root / "backend" / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    from generate_sbom import build_sbom_dict

    sbom_path = repo_root / "docs" / "03-architecture" / "sbom.cdx.json"
    committed = json.loads(sbom_path.read_text(encoding="utf-8"))
    assert build_sbom_dict() == committed
    assert committed["bomFormat"] == "CycloneDX"
    assert len(committed["components"]) >= 25
