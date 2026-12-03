"""Background task stubs for M0 verification; durable outbox tasks added in M2+."""

from __future__ import annotations

from workers.celery_app import celery_app


@celery_app.task(name="freightops.system.ping")
def system_ping() -> dict[str, str]:
    """Verify worker task registration and serialization without side effects."""
    return {"status": "pong", "service": "freightops-worker"}
