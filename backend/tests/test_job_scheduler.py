"""FR-22: the optional scheduler relays every active tenant's jobs, each under its own tenant."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest
from app.core.database import build_session_factory
from app.organizations.models import Organization
from app.workflows.models import Job, OutboxEvent
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from workers import tasks  # noqa: E402
from workers.celery_app import build_beat_schedule  # noqa: E402


def _pending_job(engine: Engine, tenant_id: uuid.UUID) -> uuid.UUID:
    job_id = uuid.uuid4()
    with build_session_factory(engine)() as db:
        db.add(
            Job(
                tenant_id=tenant_id,
                id=job_id,
                workflow_type="email_intake",
                subject_id=uuid.uuid4(),
                stage="queued",
                correlation_id="scheduler",
            )
        )
        db.flush()
        db.add(OutboxEvent(tenant_id=tenant_id, id=uuid.uuid4(), job_id=job_id, event_type="e"))
        db.commit()
    return job_id


def test_every_active_tenant_is_relayed_and_suspended_ones_are_not(
    sqlite_engine: Engine, seeded_tenants: SeededTenants
) -> None:
    suspended = uuid.uuid4()
    with build_session_factory(sqlite_engine)() as db:
        db.add(Organization(id=suspended, name="Suspended", status="suspended"))
        db.commit()
    job_a = _pending_job(sqlite_engine, seeded_tenants.tenant_a_id)
    job_b = _pending_job(sqlite_engine, seeded_tenants.tenant_b_id)
    _pending_job(sqlite_engine, suspended)

    sent: list[tuple[uuid.UUID, uuid.UUID]] = []
    factory = build_session_factory(sqlite_engine)
    result = tasks.relay_all_tenant_outboxes(
        factory, dispatch_fn=lambda t, j, _e: sent.append((t, j))
    )
    assert sorted(sent) == sorted(
        [(seeded_tenants.tenant_a_id, job_a), (seeded_tenants.tenant_b_id, job_b)]
    )
    assert result == {"tenants": 2, "published": 2, "failed_tenants": 0}

    # Already-sent events are not sent again.
    sent.clear()
    tasks.relay_all_tenant_outboxes(factory, dispatch_fn=lambda t, j, _e: sent.append((t, j)))
    assert sent == []


def test_one_tenant_failing_does_not_stop_the_others(
    sqlite_engine: Engine, seeded_tenants: SeededTenants, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_b = _pending_job(sqlite_engine, seeded_tenants.tenant_b_id)
    real_relay = tasks.run_outbox_relay_with_session

    def relay(factory, *, tenant_id, **kwargs):  # type: ignore[no-untyped-def]
        if tenant_id == seeded_tenants.tenant_a_id:
            raise RuntimeError("database hiccup")
        return real_relay(factory, tenant_id=tenant_id, **kwargs)

    monkeypatch.setattr(tasks, "run_outbox_relay_with_session", relay)
    sent: list[uuid.UUID] = []
    result = tasks.relay_all_tenant_outboxes(
        build_session_factory(sqlite_engine), dispatch_fn=lambda _t, j, _e: sent.append(j)
    )
    assert sent == [job_b]
    assert result["failed_tenants"] == 1
    with build_session_factory(sqlite_engine)() as db:
        states = set(db.scalars(select(OutboxEvent.state)).all())
    assert states == {"published"}


def test_the_schedule_is_off_unless_switched_on() -> None:
    assert build_beat_schedule({}) == {}
    assert build_beat_schedule({"ENABLE_JOB_SCHEDULER": "yes"}) == {}
    schedule = build_beat_schedule({"ENABLE_JOB_SCHEDULER": "true"})
    entry = schedule["relay-all-tenant-outboxes"]
    assert entry["task"] == "freightops.workflows.relay_all_outboxes"
    assert entry["schedule"] == 10.0
    assert entry["task"] in tasks.celery_app.tasks
    on = {"ENABLE_JOB_SCHEDULER": "True", "JOB_SCHEDULER_INTERVAL_SECONDS": "30"}
    assert build_beat_schedule(on)["relay-all-tenant-outboxes"]["schedule"] == 30.0
    for bad in ("1", "301", "-5", "1e2", "ten"):
        with pytest.raises(ValueError):
            build_beat_schedule(
                {"ENABLE_JOB_SCHEDULER": "true", "JOB_SCHEDULER_INTERVAL_SECONDS": bad}
            )
