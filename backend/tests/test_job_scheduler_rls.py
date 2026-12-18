"""FR-22/SEC-02: under the non-owner role, the scheduler relays each tenant only in its context."""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.core.config import Settings
from app.core.database import build_engine, build_session_factory, set_tenant_rls_context
from app.core.idempotency import IdempotencyRecord, purge_expired_idempotency_records
from app.organizations.models import Organization
from app.workflows.models import Job, OutboxEvent
from sqlalchemy import select

MIGRATION_URL = os.getenv("TEST_POSTGRES_MIGRATION_URL")
APP_URL = os.getenv("TEST_POSTGRES_APP_URL")

pytestmark = [
    pytest.mark.postgres_rls,
    pytest.mark.skipif(
        not (MIGRATION_URL and APP_URL),
        reason="Live PostgreSQL URLs (TEST_POSTGRES_MIGRATION_URL, TEST_POSTGRES_APP_URL) not set",
    ),
]

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from workers.tasks import purge_all_tenant_retry_keys, relay_all_tenant_outboxes  # noqa: E402


def test_scheduler_relays_each_tenant_under_its_own_rls_context() -> None:
    assert MIGRATION_URL is not None and APP_URL is not None
    env = os.environ.copy() | {"MIGRATION_DATABASE_URL": MIGRATION_URL, "DATABASE_URL": APP_URL}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(Path(__file__).resolve().parents[1]),
        check=True,
        env=env,
    )
    owner_engine = build_engine(Settings(app_env="test", database_url=MIGRATION_URL))
    app_engine = build_engine(Settings(app_env="test", database_url=APP_URL))
    try:
        tenants = [uuid.uuid4(), uuid.uuid4()]
        jobs = {}
        with build_session_factory(owner_engine)() as owner:
            for tenant_id in tenants:
                owner.add(Organization(id=tenant_id, name=f"Scheduler {tenant_id}"))
                owner.flush()
                job_id = uuid.uuid4()
                jobs[tenant_id] = job_id
                owner.add(
                    Job(
                        tenant_id=tenant_id,
                        id=job_id,
                        workflow_type="email_intake",
                        subject_id=uuid.uuid4(),
                        stage="queued",
                        correlation_id="scheduler-rls",
                    )
                )
                owner.flush()
                owner.add(
                    OutboxEvent(tenant_id=tenant_id, id=uuid.uuid4(), job_id=job_id, event_type="e")
                )
            owner.commit()

        sent: list[tuple[uuid.UUID, uuid.UUID]] = []
        app_factory = build_session_factory(app_engine)
        result = relay_all_tenant_outboxes(
            app_factory, dispatch_fn=lambda t, j, _e: sent.append((t, j))
        )
        assert result["failed_tenants"] == 0
        for tenant_id in tenants:
            # Each job went out once, labelled with the tenant it belongs to.
            assert sent.count((tenant_id, jobs[tenant_id])) == 1
        assert {j for _, j in sent} >= set(jobs.values())
        assert all(jobs.get(t, j) == j for t, j in sent)

        with app_factory() as db:
            # Without a tenant context the runtime role still sees no outbox rows at all.
            assert db.scalars(select(OutboxEvent)).all() == []
            set_tenant_rls_context(db, tenants[0])
            states = db.scalars(select(OutboxEvent.state)).all()
            assert states == ["published"]
    finally:
        owner_engine.dispose()
        app_engine.dispose()


def test_retry_key_cleanup_deletes_each_tenants_expired_keys_under_its_own_context() -> None:
    assert MIGRATION_URL is not None and APP_URL is not None
    env = os.environ.copy() | {"MIGRATION_DATABASE_URL": MIGRATION_URL, "DATABASE_URL": APP_URL}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(Path(__file__).resolve().parents[1]),
        check=True,
        env=env,
    )
    owner_engine = build_engine(Settings(app_env="test", database_url=MIGRATION_URL))
    app_engine = build_engine(Settings(app_env="test", database_url=APP_URL))
    now = datetime.now(tz=UTC)
    try:
        tenants = [uuid.uuid4(), uuid.uuid4()]
        with build_session_factory(owner_engine)() as owner:
            for tenant_id in tenants:
                owner.add(Organization(id=tenant_id, name=f"Retry keys {tenant_id}"))
                owner.flush()
                for name, age in (("old", timedelta(hours=25)), ("new", timedelta(hours=1))):
                    owner.add(
                        IdempotencyRecord(
                            tenant_id=tenant_id,
                            id=uuid.uuid4(),
                            actor_id=uuid.uuid4(),
                            route="POST:/api/v1/customers",
                            idempotency_key=f"{name}-{tenant_id}",
                            request_hash="0" * 64,
                            response_status=201,
                            response_body={"id": str(uuid.uuid4())},
                            created_at=now - age,
                        )
                    )
            owner.commit()

        app_factory = build_session_factory(app_engine)
        with app_factory() as db:
            # Without a tenant context the runtime role can delete nothing.
            assert purge_expired_idempotency_records(db, tenant_id=tenants[0], now=now) == 0
            db.commit()

        result = purge_all_tenant_retry_keys(app_factory, now=now)
        assert result["failed_tenants"] == 0
        assert result["removed"] >= 2

        with build_session_factory(owner_engine)() as owner:
            left = set(
                owner.scalars(
                    select(IdempotencyRecord.idempotency_key).where(
                        IdempotencyRecord.tenant_id.in_(tenants)
                    )
                ).all()
            )
        assert left == {f"new-{t}" for t in tenants}
    finally:
        owner_engine.dispose()
        app_engine.dispose()
