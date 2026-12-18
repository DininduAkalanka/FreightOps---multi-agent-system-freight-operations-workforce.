"""Celery application configuration with bounded retries and non-authoritative queue semantics."""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

from celery import Celery

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

celery_app = Celery(
    "freightops_workers",
    broker=REDIS_URL,
    backend=REDIS_URL,
    include=["workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    broker_connection_retry_on_startup=True,
    task_default_max_retries=2,  # Initial attempt + 2 retries per workflow-orchestration.md
)

MIN_INTERVAL_SECONDS = 2
MAX_INTERVAL_SECONDS = 300
DEFAULT_INTERVAL_SECONDS = 10
#: Saved retry keys live 24 hours; an hourly cleanup keeps any key at most an hour past that.
RETRY_KEY_CLEANUP_SECONDS = 3600.0


def build_beat_schedule(env: Mapping[str, str]) -> dict[str, dict[str, Any]]:
    """Jobs run by themselves only where the scheduler is switched on (off by default).

    Run one scheduler (`celery beat`) per deployment; a second only sends duplicate,
    harmless deliveries.
    """
    if env.get("ENABLE_JOB_SCHEDULER", "").strip().lower() != "true":
        return {}
    raw = env.get("JOB_SCHEDULER_INTERVAL_SECONDS", str(DEFAULT_INTERVAL_SECONDS)).strip()
    if not raw.isdigit() or not MIN_INTERVAL_SECONDS <= int(raw) <= MAX_INTERVAL_SECONDS:
        raise ValueError(
            "JOB_SCHEDULER_INTERVAL_SECONDS must be a whole number from "
            f"{MIN_INTERVAL_SECONDS} to {MAX_INTERVAL_SECONDS}."
        )
    interval = int(raw)
    return {
        "relay-all-tenant-outboxes": {
            "task": "freightops.workflows.relay_all_outboxes",
            "schedule": float(interval),
            # A missed tick is simply covered by the next one.
            "options": {"expires": float(interval)},
        },
        "purge-expired-retry-keys": {
            "task": "freightops.maintenance.purge_retry_keys",
            "schedule": RETRY_KEY_CLEANUP_SECONDS,
            "options": {"expires": RETRY_KEY_CLEANUP_SECONDS},
        },
    }


celery_app.conf.beat_schedule = build_beat_schedule(os.environ)
