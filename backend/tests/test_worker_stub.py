"""M0 worker scaffold tests verifying Celery bounded retry and ack configuration."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from workers.celery_app import celery_app  # noqa: E402
from workers.tasks import system_ping  # noqa: E402


def test_celery_bounded_retry_and_late_ack_defaults() -> None:
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.task_reject_on_worker_lost is True
    assert celery_app.conf.task_default_max_retries == 2
    assert celery_app.conf.enable_utc is True


def test_system_ping_task_runs_synchronously() -> None:
    assert system_ping() == {"status": "pong", "service": "freightops-worker"}
