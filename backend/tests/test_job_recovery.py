"""FR-22/TC-21: failed, crashed and superseded job attempts recover without double effects."""

from __future__ import annotations

import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.database import build_session_factory
from app.organizations.models import Organization
from app.workflows.models import Job, OutboxEvent
from app.workflows.service import claim_job_lease, execute_job_step, relay_pending_outbox_events
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from tests.conftest import SeededTenants

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from workers.tasks import run_outbox_job_with_session  # noqa: E402

_T0 = datetime(2026, 6, 1, tzinfo=UTC)


def _job(
    engine: Engine,
    tenant_id: uuid.UUID,
    *,
    stage: str = "queued",
    attempts: int = 0,
    workflow_type: str = "email_intake",
    lease_until: datetime | None = None,
) -> uuid.UUID:
    job_id = uuid.uuid4()
    with build_session_factory(engine)() as db:
        db.add(
            Job(
                tenant_id=tenant_id,
                id=job_id,
                workflow_type=workflow_type,
                subject_id=uuid.uuid4(),
                stage=stage,
                attempts=attempts,
                max_attempts=3,
                next_run_at=_T0,
                lease_until=lease_until,
                correlation_id="recovery",
            )
        )
        db.commit()
    return job_id


def _events(engine: Engine, reason: str) -> list[OutboxEvent]:
    with build_session_factory(engine)() as db:
        return list(
            db.scalars(
                select(OutboxEvent).where(OutboxEvent.event_type.like(f"%.{reason}.v1"))
            ).all()
        )


def _fail(_db: Session, _job: Job) -> None:
    raise TimeoutError


def test_a_temporary_failure_is_retried_until_the_last_attempt(
    sqlite_engine: Engine, seeded_tenants: SeededTenants
) -> None:
    tenant_id = seeded_tenants.tenant_a_id
    job_id = _job(sqlite_engine, tenant_id)
    now = _T0
    stages = []
    for _ in range(3):
        with build_session_factory(sqlite_engine)() as db:
            outcome = execute_job_step(
                db,
                tenant_id=tenant_id,
                job_id=job_id,
                worker_id="w",
                handler_fn=_fail,
                now=now,
            )
        stages.append(outcome.stage)
        now += timedelta(minutes=10)
    assert stages == ["retry_scheduled", "retry_scheduled", "dead_letter"]
    retries = _events(sqlite_engine, "retry")
    assert len(retries) == 2

    # The retry is delivered only once it is due.
    sent: list[str] = []
    with build_session_factory(sqlite_engine)() as db:
        relay_pending_outbox_events(
            db, tenant_id=tenant_id, dispatch_fn=lambda _t, _j, e: sent.append(e), now=_T0
        )
        assert sent == []
        relay_pending_outbox_events(
            db, tenant_id=tenant_id, dispatch_fn=lambda _t, _j, e: sent.append(e), now=now
        )
    assert sent.count("workflows.email_intake.retry.v1") == 2


def test_a_job_whose_worker_died_is_delivered_again_and_finally_gives_up(
    sqlite_engine: Engine, seeded_tenants: SeededTenants
) -> None:
    tenant_id = seeded_tenants.tenant_a_id
    job_id = _job(sqlite_engine, tenant_id)
    now = _T0

    def die(_db: Session, _job: Job) -> None:
        raise KeyboardInterrupt  # Not an Exception: nothing is recorded, as in a crash.

    for attempt in range(1, 4):
        with build_session_factory(sqlite_engine)() as db, pytest.raises(KeyboardInterrupt):
            execute_job_step(
                db,
                tenant_id=tenant_id,
                job_id=job_id,
                worker_id="w",
                handler_fn=die,
                now=now,
            )
        recoveries = _events(sqlite_engine, "recover")
        assert len(recoveries) == attempt
        due = max(event.next_run_at.replace(tzinfo=UTC) for event in recoveries)
        assert due > now
        now = due

    with build_session_factory(sqlite_engine)() as db:
        outcome = execute_job_step(
            db, tenant_id=tenant_id, job_id=job_id, worker_id="w", handler_fn=die, now=now
        )
        assert outcome.stage == "dead_letter"
        job = db.scalar(select(Job).where(Job.id == job_id))
        assert job is not None and job.last_error_code == "WORKER_LOST"


def test_a_worker_that_lost_its_job_cannot_save_its_result(
    sqlite_engine: Engine, seeded_tenants: SeededTenants
) -> None:
    tenant_id = seeded_tenants.tenant_a_id
    job_id = _job(sqlite_engine, tenant_id)
    effect_id = uuid.uuid4()

    def slow(db: Session, _job: Job) -> None:
        # While this worker runs, its lease ends and another worker takes the job.
        taken = claim_job_lease(
            db,
            tenant_id=tenant_id,
            job_id=job_id,
            worker_id="w2",
            now=_T0 + timedelta(minutes=5),
        )
        assert taken is not None
        db.commit()
        db.add(Organization(id=effect_id, name="Effect"))
        db.flush()

    with build_session_factory(sqlite_engine)() as db:
        outcome = execute_job_step(
            db, tenant_id=tenant_id, job_id=job_id, worker_id="w1", handler_fn=slow, now=_T0
        )
    assert outcome.stale_lease is True
    with build_session_factory(sqlite_engine)() as db:
        assert db.get(Organization, effect_id) is None
        job = db.scalar(select(Job).where(Job.id == job_id))
        assert job is not None and job.lease_owner == "w2"


@pytest.mark.parametrize(("minutes", "expected"), [(-1, 202), (5, 422)])
def test_an_operator_can_replay_a_stuck_job_but_not_a_running_one(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
    minutes: int,
    expected: int,
) -> None:
    job_id = _job(
        sqlite_engine,
        seeded_tenants.tenant_a_id,
        stage="processing",
        attempts=1,
        lease_until=datetime.now(tz=UTC) + timedelta(minutes=minutes),
    )
    token = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Coordinator",
        mfa_verified=False,
    )
    response = client.post(
        f"/api/v1/jobs/{job_id}/retry",
        headers={
            "Authorization": f"Bearer {token}",
            "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
        },
    )
    assert response.status_code == expected


def test_an_uploaded_document_job_completes(
    sqlite_engine: Engine, seeded_tenants: SeededTenants, test_settings: Settings
) -> None:
    job_id = _job(
        sqlite_engine,
        seeded_tenants.tenant_a_id,
        stage="ready_for_extraction",
        workflow_type="document_scan",
    )
    result = run_outbox_job_with_session(
        build_session_factory(sqlite_engine),
        settings=test_settings,
        tenant_id=seeded_tenants.tenant_a_id,
        job_id=job_id,
    )
    assert result["stage"] == "completed"
