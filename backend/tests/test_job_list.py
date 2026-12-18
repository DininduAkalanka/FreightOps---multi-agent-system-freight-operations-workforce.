"""FR-22: operators can list their workspace's jobs, newest first, by stage, one page at a time."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from app.auth.mock_oidc import MockOIDCAdapter
from app.workflows.models import Job
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from tests.conftest import SeededTenants

_BASE = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def _headers(
    mock_oidc: MockOIDCAdapter, tenant_id: uuid.UUID, subject: str, email: str
) -> dict[str, str]:
    token = mock_oidc.issue_mock_token(
        subject=subject, email=email, display_name=subject, mfa_verified=True
    )
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": str(tenant_id)}


def _coord(mock_oidc: MockOIDCAdapter, seeded: SeededTenants) -> dict[str, str]:
    return _headers(mock_oidc, seeded.tenant_a_id, "sub-coord-a", "coord@alpha.example.invalid")


def _add_jobs(engine: Engine, tenant_id: uuid.UUID, stages: list[str]) -> list[uuid.UUID]:
    """Add jobs one minute apart (oldest first); return their IDs in that order."""
    ids = []
    with Session(engine) as db:
        for n, stage in enumerate(stages):
            job_id = uuid.uuid4()
            ids.append(job_id)
            db.add(
                Job(
                    tenant_id=tenant_id,
                    id=job_id,
                    workflow_type="email_intake",
                    subject_id=uuid.uuid4(),
                    stage=stage,
                    last_error_code="PARSER_TIMEOUT" if stage == "dead_letter" else None,
                    correlation_id=f"list-{n}",
                    created_at=_BASE + timedelta(minutes=n),
                )
            )
        db.commit()
    return ids


def test_jobs_are_listed_newest_first_one_page_at_a_time(
    client: TestClient,
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    ids = _add_jobs(sqlite_engine, seeded_tenants.tenant_a_id, ["queued"] * 5)
    headers = _coord(mock_oidc, seeded_tenants)
    first = client.get("/api/v1/jobs", headers=headers, params={"limit": 3})
    assert first.status_code == 200, first.text
    page = first.json()
    assert [j["id"] for j in page["items"]] == [str(i) for i in reversed(ids[2:])]
    assert page["has_more"] is True
    second = client.get(
        "/api/v1/jobs", headers=headers, params={"limit": 3, "cursor": page["next_cursor"]}
    )
    assert second.status_code == 200, second.text
    assert [j["id"] for j in second.json()["items"]] == [str(ids[1]), str(ids[0])]
    assert second.json()["has_more"] is False
    assert second.json()["next_cursor"] is None


def test_only_the_active_workspaces_jobs_are_listed(
    client: TestClient,
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    mine = _add_jobs(sqlite_engine, seeded_tenants.tenant_a_id, ["queued"])
    _add_jobs(sqlite_engine, seeded_tenants.tenant_b_id, ["queued", "dead_letter"])
    res = client.get("/api/v1/jobs", headers=_coord(mock_oidc, seeded_tenants))
    assert res.status_code == 200, res.text
    assert [j["id"] for j in res.json()["items"]] == [str(mine[0])]
    assert {j["tenant_id"] for j in res.json()["items"]} == {str(seeded_tenants.tenant_a_id)}


def test_the_stage_filter_finds_jobs_that_need_an_operator(
    client: TestClient,
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    ids = _add_jobs(
        sqlite_engine,
        seeded_tenants.tenant_a_id,
        ["completed", "dead_letter", "queued", "dead_letter"],
    )
    res = client.get(
        "/api/v1/jobs", headers=_coord(mock_oidc, seeded_tenants), params={"stage": "dead_letter"}
    )
    assert res.status_code == 200, res.text
    items = res.json()["items"]
    assert [j["id"] for j in items] == [str(ids[3]), str(ids[1])]
    assert {j["last_error_code"] for j in items} == {"PARSER_TIMEOUT"}


@pytest.mark.parametrize("bad", ["done", "DEAD_LETTER", "", "dead_letter;drop"])
def test_an_unknown_stage_is_refused(
    client: TestClient, mock_oidc: MockOIDCAdapter, seeded_tenants: SeededTenants, bad: str
) -> None:
    res = client.get(
        "/api/v1/jobs", headers=_coord(mock_oidc, seeded_tenants), params={"stage": bad}
    )
    assert res.status_code == 422, res.text


def test_a_cursor_only_works_with_the_filter_it_was_made_for(
    client: TestClient,
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    _add_jobs(sqlite_engine, seeded_tenants.tenant_a_id, ["dead_letter"] * 3)
    headers = _coord(mock_oidc, seeded_tenants)
    page = client.get(
        "/api/v1/jobs", headers=headers, params={"stage": "dead_letter", "limit": 1}
    ).json()
    assert page["next_cursor"]
    unfiltered = client.get("/api/v1/jobs", headers=headers, params={"cursor": page["next_cursor"]})
    assert unfiltered.status_code == 400, unfiltered.text
    assert unfiltered.json()["code"] == "INVALID_CURSOR"


def test_listing_jobs_needs_a_workspace_member(
    client: TestClient, mock_oidc: MockOIDCAdapter, seeded_tenants: SeededTenants
) -> None:
    assert client.get("/api/v1/jobs").status_code == 401
    outsider = _headers(
        mock_oidc, seeded_tenants.tenant_b_id, "sub-coord-a", "coord@alpha.example.invalid"
    )
    assert client.get("/api/v1/jobs", headers=outsider).status_code == 403
