"""TC-21: Outbox replay after crash, fencing-token lease expiry, bounded retries, and DLQ."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from app.auth.mock_oidc import MockOIDCAdapter
from app.core.database import build_session_factory
from app.workflows.models import Job, OutboxEvent
from app.workflows.service import (
    claim_job_lease,
    complete_leased_job,
    execute_job_step,
    relay_pending_outbox_events,
)
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants


def _seed_job_and_outbox(
    sqlite_engine: Engine, *, tenant_id: uuid.UUID, max_attempts: int = 3
) -> tuple[uuid.UUID, uuid.UUID]:
    job_id = uuid.uuid4()
    outbox_id = uuid.uuid4()
    with build_session_factory(sqlite_engine)() as db:
        db.add(
            Job(
                tenant_id=tenant_id,
                id=job_id,
                workflow_type="email_intake",
                subject_id=uuid.uuid4(),
                stage="quarantined",
                attempts=0,
                max_attempts=max_attempts,
                correlation_id="tc21-trace",
            )
        )
        db.flush()
        db.add(
            OutboxEvent(
                tenant_id=tenant_id,
                id=outbox_id,
                job_id=job_id,
                event_type="inbox.email_ingested.v1",
                state="pending",
            )
        )
        db.commit()
    return job_id, outbox_id


def test_tc21_outbox_replay_after_broker_crash_and_duplicate_delivery_safe(
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    job_id, outbox_id = _seed_job_and_outbox(
        sqlite_engine, tenant_id=seeded_tenants.tenant_a_id
    )
    session_factory = build_session_factory(sqlite_engine)
    dispatched: list[tuple[uuid.UUID, uuid.UUID]] = []

    # 1. Simulate broker unavailable after DB commit -> event stays pending.
    def _failing_broker(_t: uuid.UUID, _j: uuid.UUID, _evt: str) -> None:
        raise ConnectionError("Redis unavailable")

    with session_factory() as db:
        published = relay_pending_outbox_events(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            dispatch_fn=_failing_broker,
        )
        db.commit()
        assert published == 0
        evt = db.scalar(select(OutboxEvent).where(OutboxEvent.id == outbox_id))
        assert evt is not None and evt.state == "pending"

    # 2. Relay replays once broker recovers (advance clock past backoff).
    def _healthy_broker(t: uuid.UUID, j: uuid.UUID, _evt: str) -> None:
        dispatched.append((t, j))

    with session_factory() as db:
        published = relay_pending_outbox_events(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            dispatch_fn=_healthy_broker,
            now=datetime.now(tz=UTC) + timedelta(seconds=10),
        )
        db.commit()
        assert published == 1
        assert dispatched == [(seeded_tenants.tenant_a_id, job_id)]

    # 3. Duplicate delivery of same job executes handler exactly once.
    runs = 0

    def _handler(_db: object, _job: Job) -> None:
        nonlocal runs
        runs += 1

    with session_factory() as db:
        out1 = execute_job_step(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            job_id=job_id,
            worker_id="w1",
            handler_fn=_handler,
        )
        assert out1.stage == "completed"
        assert out1.deduplicated is False

    with session_factory() as db:
        out2 = execute_job_step(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            job_id=job_id,
            worker_id="w2",
            handler_fn=_handler,
        )
        assert out2.stage == "completed"
        assert out2.deduplicated is True

    assert runs == 1


def test_tc21_expired_lease_fencing_and_dead_letter_operator_retry(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    job_id, _ = _seed_job_and_outbox(
        sqlite_engine, tenant_id=seeded_tenants.tenant_a_id, max_attempts=2
    )
    session_factory = build_session_factory(sqlite_engine)
    t0 = datetime.now(tz=UTC)

    # Worker 1 claims lease (fencing_token=1) and crashes.
    with session_factory() as db:
        j1 = claim_job_lease(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            job_id=job_id,
            worker_id="worker-1",
            lease_seconds=30,
            now=t0,
        )
        assert j1 is not None and j1.fencing_token == 1
        db.commit()

    # Before lease expires, Worker 2 cannot steal the lease.
    with session_factory() as db:
        assert (
            claim_job_lease(
                db,
                tenant_id=seeded_tenants.tenant_a_id,
                job_id=job_id,
                worker_id="worker-2",
                lease_seconds=30,
                now=t0 + timedelta(seconds=10),
            )
            is None
        )

    # After lease expires, Worker 2 claims (fencing_token=2); stale Worker 1 cannot complete!
    with session_factory() as db:
        j2 = claim_job_lease(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            job_id=job_id,
            worker_id="worker-2",
            lease_seconds=30,
            now=t0 + timedelta(seconds=45),
        )
        assert j2 is not None and j2.fencing_token == 2
        stale_ok = complete_leased_job(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            job_id=job_id,
            expected_fencing_token=1,
            now=t0 + timedelta(seconds=46),
        )
        assert stale_ok is False
        db.commit()

    # Release lease via failure -> attempts == max_attempts (2) -> dead_letter!
    def _boom(_db: object, _job: Job) -> None:
        raise RuntimeError("transient_gateway_timeout")

    # Expire worker-2 lease and trigger retry exhaustion.
    with session_factory() as db:
        job_row = db.scalar(select(Job).where(Job.id == job_id))
        assert job_row is not None
        job_row.lease_until = t0
        job_row.attempts = 1
        db.commit()

    with session_factory() as db:
        outcome = execute_job_step(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            job_id=job_id,
            worker_id="worker-3",
            handler_fn=_boom,
            now=t0 + timedelta(seconds=120),
        )
        assert outcome.stage == "dead_letter"

    # Operator retries dead-lettered job via API -> 202 and resets to quarantined.
    coord_a = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Alpha Coordinator",
        mfa_verified=False,
    )
    retry_res = client.post(
        f"/api/v1/jobs/{job_id}/retry",
        headers={
            "Authorization": f"Bearer {coord_a}",
            "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
        },
    )
    assert retry_res.status_code == 202
    assert retry_res.json()["stage"] == "quarantined"
    assert retry_res.json()["attempts"] == 0

    status_res = client.get(
        f"/api/v1/jobs/{job_id}",
        headers={
            "Authorization": f"Bearer {coord_a}",
            "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
        },
    )
    assert status_res.status_code == 200
    assert status_res.json()["stage"] == "quarantined"

    # Complete job, then verify retrying a completed job returns 409 conflict.
    with session_factory() as db:
        execute_job_step(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            job_id=job_id,
            worker_id="worker-final",
            handler_fn=lambda _d, _j: None,
            now=t0 + timedelta(seconds=180),
        )

    completed_retry = client.post(
        f"/api/v1/jobs/{job_id}/retry",
        headers={
            "Authorization": f"Bearer {coord_a}",
            "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
        },
    )
    assert completed_retry.status_code == 409
    assert completed_retry.json()["code"] == "JOB_ALREADY_COMPLETED"
