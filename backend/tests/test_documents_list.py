"""UX documents: tenant-scoped, filtered and paged document list."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.database import build_session_factory
from app.documents.models import Document, StoredObject
from app.organizations.models import Membership
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants


def _headers(
    mock_oidc: MockOIDCAdapter, tenant_id: uuid.UUID, subject: str, email: str
) -> dict[str, str]:
    token = mock_oidc.issue_mock_token(
        subject=subject, email=email, display_name="Synthetic User", mfa_verified=True
    )
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": str(tenant_id)}


def _coord(mock_oidc: MockOIDCAdapter, seeded: SeededTenants) -> dict[str, str]:
    return _headers(mock_oidc, seeded.tenant_a_id, "sub-coord-a", "coord@alpha.example.invalid")


def _seed_document(
    engine: Engine,
    tenant_id: uuid.UUID,
    *,
    filename: str,
    scan_state: str,
    created: datetime,
) -> str:
    object_id = uuid.uuid4()
    document_id = uuid.uuid4()
    with build_session_factory(engine)() as db:
        db.add(
            StoredObject(
                tenant_id=tenant_id,
                id=object_id,
                object_key=f"{tenant_id}/{object_id.hex}",
                sha256="a" * 64,
                size_bytes=10,
                declared_mime="application/pdf",
                detected_mime="application/pdf",
                scan_state=scan_state,
                scan_reason="MALWARE_DETECTED" if scan_state == "blocked" else None,
                retention_deadline=created + timedelta(days=180),
            )
        )
        db.flush()
        db.add(
            Document(
                tenant_id=tenant_id,
                id=document_id,
                object_id=object_id,
                filename=filename,
                parse_status="blocked" if scan_state == "blocked" else "ready_for_extraction",
                created_at=created,
            )
        )
        db.commit()
    return str(document_id)


def test_documents_list_newest_first_without_other_tenants_or_storage_keys(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    now = datetime.now(tz=UTC)
    tenant_a = seeded_tenants.tenant_a_id
    older = _seed_document(
        sqlite_engine,
        tenant_a,
        filename="older.pdf",
        scan_state="clean",
        created=now - timedelta(minutes=10),
    )
    newer = _seed_document(
        sqlite_engine, tenant_a, filename="newer.pdf", scan_state="blocked", created=now
    )
    _seed_document(
        sqlite_engine,
        seeded_tenants.tenant_b_id,
        filename="other-tenant.pdf",
        scan_state="clean",
        created=now,
    )

    res = client.get("/api/v1/documents", headers=_coord(mock_oidc, seeded_tenants))
    assert res.status_code == 200
    body = res.json()
    assert [item["id"] for item in body["items"]] == [newer, older]
    assert body["has_more"] is False
    assert body["next_cursor"] is None
    assert body["items"][0]["scan_state"] == "blocked"
    assert body["items"][0]["scan_reason"] == "MALWARE_DETECTED"
    assert "object_key" not in body["items"][0]
    assert "other-tenant.pdf" not in res.text


def test_documents_pages_are_complete_and_cursors_are_bound_to_the_filter(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    headers = _coord(mock_oidc, seeded_tenants)
    # One shared timestamp: the ID tie-break alone must keep paging complete.
    created = datetime.now(tz=UTC)

    def seed(n: int, scan_state: str) -> str:
        return _seed_document(
            sqlite_engine,
            seeded_tenants.tenant_a_id,
            filename=f"{scan_state}-{n}.pdf",
            scan_state=scan_state,
            created=created,
        )

    clean = {seed(n, "clean") for n in range(5)}
    blocked = {seed(n, "blocked") for n in range(2)}

    def get(params: dict[str, str]) -> tuple[int, dict[str, Any]]:
        res = client.get("/api/v1/documents", headers=headers, params=params)
        return res.status_code, res.json()

    walks: list[tuple[dict[str, str], set[str]]] = [
        ({"scan_state": "clean"}, clean),
        ({}, clean | blocked),
    ]
    for filters, expected in walks:
        seen: list[str] = []
        params = {**filters, "limit": "2"}
        for _ in range(10):
            code, page = get(params)
            assert code == 200
            seen += [item["id"] for item in page["items"]]
            if page["next_cursor"] is None:
                break
            params = {**filters, "limit": "2", "cursor": page["next_cursor"]}
        assert len(seen) == len(expected)
        assert set(seen) == expected

    filtered = get({"scan_state": "clean", "limit": "2"})[1]["next_cursor"]
    unfiltered = get({"limit": "2"})[1]["next_cursor"]
    for bad in (
        {"cursor": filtered},
        {"cursor": filtered, "scan_state": "blocked"},
        {"cursor": unfiltered, "scan_state": "clean"},
        {"cursor": "not-a-cursor"},
    ):
        code, problem = get(bad)
        assert code == 400, bad
        assert problem["code"] == "INVALID_CURSOR"


@pytest.mark.parametrize("params", [{"scan_state": "unsafe"}, {"limit": "0"}, {"limit": "101"}])
def test_documents_list_rejects_unknown_filters_and_page_sizes(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    params: dict[str, str],
) -> None:
    res = client.get("/api/v1/documents", headers=_coord(mock_oidc, seeded_tenants), params=params)
    assert res.status_code == 422


def test_documents_list_requires_membership_and_a_permitted_role(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    assert client.get("/api/v1/documents").status_code == 401
    admin = _headers(
        mock_oidc, seeded_tenants.tenant_a_id, "sub-admin-a", "admin@alpha.example.invalid"
    )
    assert client.get("/api/v1/documents", headers=admin).status_code == 403
    outsider = _headers(
        mock_oidc, seeded_tenants.tenant_b_id, "sub-coord-a", "coord@alpha.example.invalid"
    )
    assert client.get("/api/v1/documents", headers=outsider).status_code == 403

    # Revoking the membership ends access immediately.
    coord = _coord(mock_oidc, seeded_tenants)
    assert client.get("/api/v1/documents", headers=coord).status_code == 200
    with build_session_factory(sqlite_engine)() as db:
        row = db.scalar(
            select(Membership).where(
                Membership.tenant_id == seeded_tenants.tenant_a_id,
                Membership.id == seeded_tenants.coord_a_membership_id,
            )
        )
        assert row is not None
        row.status = "revoked"
        db.commit()
    assert client.get("/api/v1/documents", headers=coord).status_code == 403
