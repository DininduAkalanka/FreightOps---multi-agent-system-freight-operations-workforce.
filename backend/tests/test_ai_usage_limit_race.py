"""FR-23 / NFR-12 (TC-22): the AI limit holds when several requests arrive at the same moment."""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest
from app.core.config import Settings
from app.core.database import build_engine, build_session_factory, set_tenant_rls_context
from app.core.errors import AppProblemError
from app.inquiries.gateway import GatewayInvocationResult, MockModelGatewayAdapter
from app.inquiries.service import extract_inquiry_from_email
from app.organizations.models import Organization
from app.usage.models import TenantQuota, UsageEvent
from app.usage.service import reserve_usage_event, update_tenant_quota
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants
from tests.test_m3_inquiries_api import _seed_email_row

_MIGRATION_URL = os.getenv("TEST_POSTGRES_MIGRATION_URL")
_APP_URL = os.getenv("TEST_POSTGRES_APP_URL")
_REQUESTS = 8
_live_postgres = pytest.mark.skipif(
    not (_MIGRATION_URL and _APP_URL), reason="needs a live PostgreSQL 16"
)


class _HookedGateway(MockModelGatewayAdapter):
    """Synthetic gateway that runs a hook while the model call is in progress."""

    def __init__(self, during_call: Callable[[], None]) -> None:
        self._during_call = during_call

    def classify_and_extract_inquiry(self, **kwargs: Any) -> GatewayInvocationResult:
        self._during_call()
        return super().classify_and_extract_inquiry(**kwargs)


def _used(engine: Engine, tenant_id: uuid.UUID) -> int:
    with build_session_factory(engine)() as db:
        set_tenant_rls_context(db, tenant_id)
        return db.scalar(
            select(func.count()).select_from(UsageEvent).where(UsageEvent.tenant_id == tenant_id)
        ) or 0


def _reserve(engine: Engine, tenant_id: uuid.UUID, event: str) -> str:
    with build_session_factory(engine)() as db:
        set_tenant_rls_context(db, tenant_id)
        try:
            result = reserve_usage_event(
                db, tenant_id=tenant_id, source_event_id=event, metric="ai_extraction"
            )
        except AppProblemError as exc:
            return exc.code
        return "duplicate" if result.deduplicated else "reserved"


def _together(action: Callable[[int], str]) -> list[str]:
    barrier = Barrier(_REQUESTS)

    def one(number: int) -> str:
        barrier.wait(timeout=10)
        return action(number)

    with ThreadPoolExecutor(_REQUESTS) as pool:
        return sorted(pool.map(one, range(_REQUESTS)))


def test_failed_model_call_is_counted_once_and_its_retry_is_free(
    test_settings: Settings, sqlite_engine: Engine, seeded_tenants: SeededTenants
) -> None:
    tenant = seeded_tenants.tenant_a_id
    email_id = _seed_email_row(
        sqlite_engine, tenant_id=tenant, subject="RFQ", body="Ocean CNSHA to USLAX 100 kg."
    )

    def fail() -> None:
        raise TimeoutError("synthetic provider timeout")

    factory = build_session_factory(sqlite_engine)
    with factory() as db, pytest.raises(TimeoutError):
        extract_inquiry_from_email(
            db,
            tenant_id=tenant,
            email_id=email_id,
            settings=test_settings,
            gateway=_HookedGateway(fail),
        )
    # The provider may already have charged for a call that then failed.
    assert _used(sqlite_engine, tenant) == 1

    with factory() as db:
        extract_inquiry_from_email(
            db, tenant_id=tenant, email_id=email_id, settings=test_settings
        )
    assert _used(sqlite_engine, tenant) == 1


@pytest.fixture
def live(test_settings: Settings) -> Iterator[tuple[Engine, uuid.UUID, uuid.UUID]]:
    """Runtime-role engine plus a new tenant and an acting user ID."""
    assert _MIGRATION_URL is not None and _APP_URL is not None
    subprocess.run(  # noqa: S603 - fixed local command
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "MIGRATION_DATABASE_URL": _MIGRATION_URL, "DATABASE_URL": _APP_URL},
        check=True,
    )
    engine = build_engine(
        test_settings, url_override=_APP_URL, pool_size=_REQUESTS + 2, max_overflow=2
    )
    tenant = uuid.uuid4()
    with build_session_factory(engine)() as db:
        set_tenant_rls_context(db, tenant)
        db.add(Organization(id=tenant, name=f"AI limit {tenant}"))
        db.commit()
    yield engine, tenant, uuid.uuid4()
    engine.dispose()


def _set_limit(engine: Engine, tenant: uuid.UUID, actor: uuid.UUID, limit: int) -> str:
    with build_session_factory(engine)() as db:
        set_tenant_rls_context(db, tenant)
        update_tenant_quota(db, tenant_id=tenant, actor_user_id=actor, monthly_ai_limit=limit)
    return "saved"


@pytest.mark.postgres_rls
@_live_postgres
def test_simultaneous_reservations_never_pass_the_limit(
    live: tuple[Engine, uuid.UUID, uuid.UUID],
) -> None:
    engine, tenant, actor = live
    _set_limit(engine, tenant, actor, 3)
    outcomes = _together(lambda number: _reserve(engine, tenant, f"evt-{number}"))
    assert outcomes == ["AI_QUOTA_EXCEEDED"] * (_REQUESTS - 3) + ["reserved"] * 3
    assert _used(engine, tenant) == 3


@pytest.mark.postgres_rls
@_live_postgres
def test_same_event_reserved_at_the_same_moment_is_counted_once(
    live: tuple[Engine, uuid.UUID, uuid.UUID],
) -> None:
    engine, tenant, actor = live
    _set_limit(engine, tenant, actor, 1)
    outcomes = _together(lambda _: _reserve(engine, tenant, "same-event"))
    assert outcomes == ["duplicate"] * (_REQUESTS - 1) + ["reserved"]
    assert _used(engine, tenant) == 1


@pytest.mark.postgres_rls
@_live_postgres
def test_usage_is_counted_before_the_model_call_and_no_lock_is_held_during_it(
    test_settings: Settings, live: tuple[Engine, uuid.UUID, uuid.UUID]
) -> None:
    engine, tenant, actor = live
    _set_limit(engine, tenant, actor, 1)
    email_id = _seed_live_email(engine, tenant)
    during_call: list[str] = []

    def another_request() -> None:
        with ThreadPoolExecutor(1) as pool:
            during_call.append(
                pool.submit(_reserve, engine, tenant, "other-email").result(timeout=10)
            )

    with build_session_factory(engine)() as db:
        set_tenant_rls_context(db, tenant)
        extract_inquiry_from_email(
            db,
            tenant_id=tenant,
            email_id=email_id,
            settings=test_settings,
            gateway=_HookedGateway(another_request),
        )
    assert during_call[0] == "AI_QUOTA_EXCEEDED"
    assert _used(engine, tenant) == 1


@pytest.mark.postgres_rls
@_live_postgres
def test_first_limit_saved_by_several_admins_at_once_never_fails(
    live: tuple[Engine, uuid.UUID, uuid.UUID],
) -> None:
    engine, tenant, actor = live
    assert _together(lambda number: _set_limit(engine, tenant, actor, 10 + number)) == [
        "saved"
    ] * _REQUESTS
    with build_session_factory(engine)() as db:
        set_tenant_rls_context(db, tenant)
        quota = db.scalar(select(TenantQuota).where(TenantQuota.tenant_id == tenant))
        assert quota is not None and quota.version == _REQUESTS


def _seed_live_email(engine: Engine, tenant: uuid.UUID) -> uuid.UUID:
    from datetime import UTC, datetime, timedelta

    from app.documents.models import StoredObject
    from app.inbox.models import Email

    email_id, object_id = uuid.uuid4(), uuid.uuid4()
    now = datetime.now(tz=UTC)
    with build_session_factory(engine)() as db:
        set_tenant_rls_context(db, tenant)
        db.add(
            StoredObject(
                tenant_id=tenant,
                id=object_id,
                object_key=f"{tenant}/raw/{object_id}",
                sha256="c" * 64,
                size_bytes=10,
                declared_mime="message/rfc822",
                detected_mime="message/rfc822",
                scan_state="clean",
                retention_deadline=now + timedelta(days=30),
            )
        )
        db.flush()
        db.add(
            Email(
                tenant_id=tenant,
                id=email_id,
                provider="mock_forwarding",
                account_id="acct-limit",
                provider_event_id=f"evt-{email_id}",
                message_id=f"{email_id}@acme.example.invalid",
                received_at=now,
                sender="buyer@client.example.invalid",
                recipient_alias="rfq@acme.example.invalid",
                subject="RFQ",
                sanitized_text_preview="Ocean CNSHA to USLAX 100 kg.",
                raw_object_id=object_id,
                scan_state="clean",
            )
        )
        db.commit()
    return email_id
