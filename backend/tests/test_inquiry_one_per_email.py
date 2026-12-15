"""At most one inquiry per source email: unique index, extraction re-check, PostgreSQL lock."""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from app.audit.models import AuditEvent
from app.core.config import Settings
from app.core.database import build_engine, build_session_factory, set_tenant_rls_context
from app.inquiries.gateway import GatewayInvocationResult, MockModelGatewayAdapter
from app.inquiries.models import Inquiry
from app.inquiries.service import _lock_email_and_find_inquiry, extract_inquiry_from_email
from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, OperationalError
from tests.conftest import SeededTenants
from tests.test_m3_inquiries_api import _seed_email_row


def _inquiry(tenant_id: uuid.UUID, email_id: uuid.UUID | None) -> Inquiry:
    return Inquiry(
        tenant_id=tenant_id,
        id=uuid.uuid4(),
        email_id=email_id,
        status="needs_review",
        current_revision=1,
        classification="rfq",
        classification_reason="synthetic",
        review_required=True,
        warnings=[],
        version=1,
    )


def test_database_allows_one_inquiry_per_email(
    sqlite_engine: Engine, seeded_tenants: SeededTenants
) -> None:
    tenant = seeded_tenants.tenant_a_id
    email_id = _seed_email_row(sqlite_engine, tenant_id=tenant, subject="RFQ", body="CNSHA")
    factory = build_session_factory(sqlite_engine)
    with factory() as db:
        # Requests entered by hand have no email; any number of them is fine.
        db.add_all([_inquiry(tenant, None), _inquiry(tenant, None), _inquiry(tenant, email_id)])
        db.commit()
        db.add(_inquiry(tenant, email_id))
        with pytest.raises(IntegrityError):
            db.commit()


class _RacingGateway(MockModelGatewayAdapter):
    """While the model runs, someone else saves an inquiry for the same email."""

    def __init__(self, on_call: Any) -> None:
        self._on_call = on_call

    def classify_and_extract_inquiry(self, **kwargs: Any) -> GatewayInvocationResult:
        self._on_call()
        return super().classify_and_extract_inquiry(**kwargs)


def test_extraction_keeps_the_inquiry_saved_while_the_model_ran(
    test_settings: Settings, sqlite_engine: Engine, seeded_tenants: SeededTenants
) -> None:
    tenant = seeded_tenants.tenant_a_id
    email_id = _seed_email_row(
        sqlite_engine, tenant_id=tenant, subject="RFQ", body="Ocean CNSHA to USLAX 100 kg."
    )
    factory = build_session_factory(sqlite_engine)
    with factory() as db:
        manual = _inquiry(tenant, email_id)

        def save_manual_inquiry() -> None:
            db.add(manual)
            db.flush()

        result = extract_inquiry_from_email(
            db,
            tenant_id=tenant,
            email_id=email_id,
            settings=test_settings,
            gateway=_RacingGateway(save_manual_inquiry),
            correlation_id="race-test",
        )
        assert result.id == manual.id
        ids = db.scalars(select(Inquiry.id).where(Inquiry.email_id == email_id)).all()
        assert ids == [manual.id]
        actions = db.scalars(
            select(AuditEvent.action).where(AuditEvent.correlation_id == "race-test")
        ).all()
        assert "inquiry.extraction_discarded" in actions


MIGRATION_URL = os.getenv("TEST_POSTGRES_MIGRATION_URL")
APP_URL = os.getenv("TEST_POSTGRES_APP_URL")


@pytest.mark.postgres_rls
@pytest.mark.skipif(
    not (MIGRATION_URL and APP_URL),
    reason="Live PostgreSQL URLs (TEST_POSTGRES_MIGRATION_URL, TEST_POSTGRES_APP_URL) not set",
)
def test_postgres_serializes_inquiry_creation_per_email() -> None:
    """Under the runtime role, the email lock blocks a second writer and the index holds."""
    from app.documents.models import StoredObject
    from app.inbox.models import Email
    from app.organizations.models import Organization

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
        tenant, email_id, obj_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        with build_session_factory(owner_engine)() as owner:
            set_tenant_rls_context(owner, tenant)
            owner.add(Organization(id=tenant, name=f"One inquiry {tenant}"))
            owner.flush()
            now = datetime.now(tz=UTC)
            owner.add(
                StoredObject(
                    tenant_id=tenant,
                    id=obj_id,
                    object_key=f"tenants/{tenant}/raw/{obj_id}.eml",
                    sha256="c" * 64,
                    size_bytes=10,
                    declared_mime="message/rfc822",
                    detected_mime="message/rfc822",
                    scan_state="clean",
                    retention_deadline=now + timedelta(days=30),
                )
            )
            owner.flush()
            owner.add(
                Email(
                    tenant_id=tenant,
                    id=email_id,
                    provider="mock_forwarding",
                    account_id="acct-pg",
                    provider_event_id=f"evt-{email_id}",
                    message_id=f"pg-{email_id}@alpha.example.invalid",
                    received_at=now,
                    sender="buyer@client.example.invalid",
                    recipient_alias="rfq@alpha.example.invalid",
                    subject="RFQ",
                    sanitized_text_preview="CNSHA",
                    raw_object_id=obj_id,
                    scan_state="clean",
                )
            )
            owner.commit()

        app_factory = build_session_factory(app_engine)
        with app_factory() as first, app_factory() as second:
            set_tenant_rls_context(first, tenant)
            assert _lock_email_and_find_inquiry(first, tenant_id=tenant, email_id=email_id) is None
            first.add(_inquiry(tenant, email_id))
            first.flush()

            # A second writer cannot take the email lock while the first one holds it.
            set_tenant_rls_context(second, tenant)
            with pytest.raises(OperationalError):
                second.execute(
                    text(
                        "SELECT id FROM emails WHERE tenant_id = :t AND id = :e "
                        "FOR UPDATE NOWAIT"
                    ),
                    {"t": tenant, "e": email_id},
                )
            second.rollback()
            first.commit()

            # After the first commits, the second writer sees its inquiry, and the index refuses
            # a duplicate from any writer that skipped the lock.
            set_tenant_rls_context(second, tenant)
            assert _lock_email_and_find_inquiry(second, tenant_id=tenant, email_id=email_id)
            second.add(_inquiry(tenant, email_id))
            with pytest.raises(IntegrityError):
                second.flush()
            second.rollback()
    finally:
        owner_engine.dispose()
        app_engine.dispose()
