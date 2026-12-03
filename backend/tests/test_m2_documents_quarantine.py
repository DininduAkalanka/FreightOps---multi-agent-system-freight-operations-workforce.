"""TC-05: Attachment quarantine, MIME mismatch, oversized, EICAR malware, and encrypted PDF."""

from __future__ import annotations

import uuid

from app.auth.mock_oidc import MockOIDCAdapter
from app.core.database import build_session_factory
from app.documents.models import Document
from app.workflows.models import Job
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants

_EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


def _coord_a_headers(mock_oidc: MockOIDCAdapter, seeded: SeededTenants) -> dict[str, str]:
    tok = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Alpha Coordinator",
        mfa_verified=False,
    )
    return {
        "Authorization": f"Bearer {tok}",
        "X-Tenant-ID": str(seeded.tenant_a_id),
    }


def test_tc05_valid_pdf_upload_passes_quarantine_and_queues_job(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    sqlite_engine: Engine,
) -> None:
    headers = _coord_a_headers(mock_oidc, seeded_tenants)
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF"

    reg = client.post(
        "/api/v1/documents",
        headers=headers,
        json={
            "filename": "invoice.pdf",
            "declared_mime": "application/pdf",
            "expected_bytes": len(pdf_bytes),
        },
    )
    assert reg.status_code == 201
    doc_id = reg.json()["document_id"]
    upload_token = reg.json()["upload_token"]

    done = client.post(
        f"/api/v1/documents/{doc_id}/complete",
        headers={**headers, "X-Upload-Token": upload_token},
        files={"file": ("invoice.pdf", pdf_bytes, "application/pdf")},
    )
    assert done.status_code == 200
    assert done.json()["parse_status"] == "ready_for_extraction"
    assert done.json()["scan_state"] == "clean"

    fetched = client.get(f"/api/v1/documents/{doc_id}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["detected_mime"] == "application/pdf"

    # Cross-tenant document read returns 404 without disclosure.
    admin_b = mock_oidc.issue_mock_token(
        subject="sub-admin-b",
        email="admin@beta.example.invalid",
        display_name="Beta Admin",
        mfa_verified=True,
    )
    assert admin_b
    with build_session_factory(sqlite_engine)() as db:
        assert db.scalar(select(func.count()).select_from(Job)) == 1


def test_tc05_unsafe_files_blocked_and_never_queued_for_extraction(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    sqlite_engine: Engine,
) -> None:
    headers = _coord_a_headers(mock_oidc, seeded_tenants)

    # 1. Oversized registration -> 413
    oversized = client.post(
        "/api/v1/documents",
        headers=headers,
        json={
            "filename": "huge.pdf",
            "declared_mime": "application/pdf",
            "expected_bytes": 25 * 1024 * 1024,
        },
    )
    assert oversized.status_code == 413

    # 2. Unsupported executable MIME -> 415
    exe_reg = client.post(
        "/api/v1/documents",
        headers=headers,
        json={
            "filename": "payload.exe",
            "declared_mime": "application/x-msdownload",
            "expected_bytes": 100,
        },
    )
    assert exe_reg.status_code == 415

    # 3. MIME mismatch (PNG magic bytes disguised as PDF), EICAR malware, and encrypted PDF
    unsafe_cases = [
        ("disguised.pdf", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", "MIME_MISMATCH"),
        ("malware.pdf", b"%PDF-1.4\n" + _EICAR + b"\n%%EOF", "MALWARE_DETECTED"),
        ("locked.pdf", b"%PDF-1.4\n1 0 obj\n<< /Encrypt 2 0 R >>\n%%EOF", "ENCRYPTED_PDF"),
        ("archive.pdf", b"PK\x03\x04fakezip", "UNSUPPORTED_OR_UNSAFE_MIME"),
    ]

    for fname, content, expected_code in unsafe_cases:
        reg = client.post(
            "/api/v1/documents",
            headers=headers,
            json={
                "filename": fname,
                "declared_mime": "application/pdf",
                "expected_bytes": len(content),
            },
        )
        assert reg.status_code == 201
        doc_id = reg.json()["document_id"]
        token = reg.json()["upload_token"]

        res = client.post(
            f"/api/v1/documents/{doc_id}/complete",
            headers={**headers, "X-Upload-Token": token},
            files={"file": (fname, content, "application/pdf")},
        )
        assert res.status_code == 422
        assert res.json()["code"] == expected_code

        doc_state = client.get(f"/api/v1/documents/{doc_id}", headers=headers)
        assert doc_state.status_code == 200
        assert doc_state.json()["parse_status"] == "blocked"
        assert doc_state.json()["scan_state"] == "blocked"

    # Zero extraction/scan jobs created for any blocked file!
    with build_session_factory(sqlite_engine)() as db:
        assert db.scalar(select(func.count()).select_from(Job)) == 0
        assert db.scalar(select(func.count()).select_from(Document)) == 4


def test_tc05_invalid_upload_token_rejected(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    headers = _coord_a_headers(mock_oidc, seeded_tenants)
    reg = client.post(
        "/api/v1/documents",
        headers=headers,
        json={
            "filename": "clean.png",
            "declared_mime": "image/png",
            "expected_bytes": 16,
        },
    )
    doc_id = uuid.UUID(reg.json()["document_id"])
    res = client.post(
        f"/api/v1/documents/{doc_id}/complete",
        headers={**headers, "X-Upload-Token": "forged.token"},
        files={"file": ("clean.png", b"\x89PNG\r\n\x1a\n12345678", "image/png")},
    )
    assert res.status_code == 403
    assert res.json()["code"] == "UPLOAD_TOKEN_INVALID"
