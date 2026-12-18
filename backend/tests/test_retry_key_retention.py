"""SEC-05 / privacy retention: a saved Idempotency-Key lasts 24 hours, then it is gone.

A key older than 24 hours is treated as unused, and the scheduled cleanup deletes such keys
for each tenant in its own transaction.
"""

from __future__ import annotations

import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.auth.mock_oidc import MockOIDCAdapter
from app.core.database import build_session_factory
from app.core.idempotency import (
    RETRY_KEY_LIFETIME,
    IdempotencyRecord,
    purge_expired_idempotency_records,
)
from app.customers.models import Customer
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from tests.conftest import SeededTenants

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from workers import tasks  # noqa: E402
from workers.celery_app import build_beat_schedule  # noqa: E402

_NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


def _coord_headers(mock_oidc: MockOIDCAdapter, tenant_id: uuid.UUID) -> dict[str, str]:
    token = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Coordinator A",
        mfa_verified=True,
    )
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": str(tenant_id)}


def _age_keys(engine: Engine, key: str, by: timedelta) -> None:
    with Session(engine) as db:
        db.execute(
            update(IdempotencyRecord)
            .where(IdempotencyRecord.idempotency_key == key)
            .values(created_at=datetime.now(tz=UTC) - by)
        )
        db.commit()


def _key(
    tenant_id: uuid.UUID, name: str, created_at: datetime, actor_id: uuid.UUID
) -> IdempotencyRecord:
    return IdempotencyRecord(
        tenant_id=tenant_id,
        id=uuid.uuid4(),
        actor_id=actor_id,
        route="POST:/api/v1/customers",
        idempotency_key=name,
        request_hash="0" * 64,
        response_status=201,
        response_body={"id": str(uuid.uuid4())},
        created_at=created_at,
    )


def _keys_left(engine: Engine) -> set[str]:
    with Session(engine) as db:
        return set(db.scalars(select(IdempotencyRecord.idempotency_key)).all())


def test_the_lifetime_is_24_hours() -> None:
    assert timedelta(hours=24) == RETRY_KEY_LIFETIME


def test_a_key_older_than_24_hours_counts_as_unused(
    client: TestClient,
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    headers = {
        **_coord_headers(mock_oidc, seeded_tenants.tenant_a_id),
        "Idempotency-Key": "day-old-key",
    }
    body = {"name": "Day Old Ltd", "external_ref": "DAY-1", "contact_email": "a@day.invalid"}
    first = client.post("/api/v1/customers", headers=headers, json=body)
    assert first.status_code == 201, first.text

    # Within 24 hours a retry returns the first record.
    _age_keys(sqlite_engine, "day-old-key", timedelta(hours=23))
    again = client.post("/api/v1/customers", headers=headers, json=body)
    assert again.json()["id"] == first.json()["id"]

    # After 24 hours the key is free again: another body is not refused, and it creates.
    _age_keys(sqlite_engine, "day-old-key", timedelta(hours=25))
    later = {**body, "external_ref": "DAY-2"}
    reused = client.post("/api/v1/customers", headers=headers, json=later)
    assert reused.status_code == 201, reused.text
    assert reused.json()["id"] != first.json()["id"]
    with Session(sqlite_engine) as db:
        assert db.scalar(select(func.count()).select_from(Customer)) == 2
        kept = db.scalars(
            select(IdempotencyRecord).where(IdempotencyRecord.idempotency_key == "day-old-key")
        ).all()
    assert [k.response_body for k in kept] == [{"id": reused.json()["id"]}]


def test_purge_removes_only_that_tenants_expired_keys(
    sqlite_engine: Engine, seeded_tenants: SeededTenants
) -> None:
    a, b = seeded_tenants.tenant_a_id, seeded_tenants.tenant_b_id
    actor = seeded_tenants.coord_a_user_id
    with Session(sqlite_engine) as db:
        db.add_all(
            [
                _key(a, "a-old", _NOW - timedelta(hours=25), actor),
                _key(a, "a-edge", _NOW - timedelta(hours=23, minutes=59), actor),
                _key(a, "a-new", _NOW - timedelta(minutes=5), actor),
                _key(b, "b-old", _NOW - timedelta(days=3), actor),
            ]
        )
        db.commit()
        removed = purge_expired_idempotency_records(db, tenant_id=a, now=_NOW)
        db.commit()
    assert removed == 1
    assert _keys_left(sqlite_engine) == {"a-edge", "a-new", "b-old"}


def test_scheduled_cleanup_purges_every_tenant(
    sqlite_engine: Engine, seeded_tenants: SeededTenants
) -> None:
    a, b = seeded_tenants.tenant_a_id, seeded_tenants.tenant_b_id
    actor = seeded_tenants.coord_a_user_id
    with Session(sqlite_engine) as db:
        db.add_all(
            [
                _key(a, "a-old", _NOW - timedelta(hours=30), actor),
                _key(a, "a-new", _NOW - timedelta(hours=1), actor),
                _key(b, "b-old", _NOW - timedelta(hours=48), actor),
            ]
        )
        db.commit()
    result = tasks.purge_all_tenant_retry_keys(build_session_factory(sqlite_engine), now=_NOW)
    assert result["removed"] == 2
    assert result["failed_tenants"] == 0
    assert _keys_left(sqlite_engine) == {"a-new"}


def test_the_cleanup_runs_hourly_only_when_the_scheduler_is_on() -> None:
    assert build_beat_schedule({}) == {}
    entry = build_beat_schedule({"ENABLE_JOB_SCHEDULER": "true"})["purge-expired-retry-keys"]
    assert entry["task"] == "freightops.maintenance.purge_retry_keys"
    assert entry["schedule"] == 3600.0
    assert entry["task"] in tasks.celery_app.tasks
