"""Pytest fixtures for FreightOps AI backend tests (synthetic test environment only)."""

from __future__ import annotations

import os
import sys
import uuid
from collections.abc import Generator
from dataclasses import dataclass

if sys.platform == "win32":
    os.environ.setdefault("DISABLE_SQLALCHEMY_CEXT", "1")

import pytest
from app.approvals import models as _approval_models  # noqa: F401
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.database import Base, build_session_factory
from app.customers import models as _cust_models  # noqa: F401
from app.documents import models as _doc_models  # noqa: F401
from app.exceptions import models as _exc_models  # noqa: F401
from app.finance import models as _finance_models  # noqa: F401
from app.inbox import models as _inbox_models  # noqa: F401
from app.inquiries import models as _inq_models  # noqa: F401
from app.knowledge import models as _knowledge_models  # noqa: F401
from app.main import create_app
from app.native_mail import models as _native_mail_models  # noqa: F401
from app.organizations.models import Membership, Organization, User
from app.outbound import models as _outbound_models  # noqa: F401
from app.privacy import models as _privacy_models  # noqa: F401
from app.quotations import models as _quote_models  # noqa: F401
from app.rates import models as _rate_models  # noqa: F401
from app.shipments import models as _ship_models  # noqa: F401
from app.tracking import models as _tracking_models  # noqa: F401
from app.usage import models as _usage_models  # noqa: F401
from app.workflows import models as _wf_models  # noqa: F401
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool


@dataclass
class SeededTenants:
    """Synthetic two-tenant fixture identifiers for TC-01..TC-03."""

    tenant_a_id: uuid.UUID
    tenant_b_id: uuid.UUID
    admin_a_user_id: uuid.UUID
    admin_a_membership_id: uuid.UUID
    coord_a_user_id: uuid.UUID
    coord_a_membership_id: uuid.UUID
    admin_b_user_id: uuid.UUID
    admin_b_membership_id: uuid.UUID


@pytest.fixture
def test_settings(tmp_path) -> Settings:  # type: ignore[no-untyped-def]
    """Return isolated synthetic test settings."""
    return Settings(
        app_env="test",
        oidc_mode="mock",
        model_gateway_mode="mock",
        allow_synthetic_seed=False,
        database_url="sqlite+pysqlite:///:memory:",
        quarantine_storage_dir=str(tmp_path / "quarantine"),
    )


@pytest.fixture
def sqlite_engine() -> Generator[Engine]:
    """Create isolated in-memory SQLite engine with M1 schema for unit/API tests."""
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fk(dbapi_conn, _conn_record) -> None:  # type: ignore[no-untyped-def]
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def client(test_settings: Settings, sqlite_engine: Engine) -> TestClient:
    """FastAPI TestClient configured with synthetic test settings and SQLite test DB."""
    app = create_app(settings=test_settings, engine=sqlite_engine)
    return TestClient(app)


@pytest.fixture
def mock_oidc(test_settings: Settings) -> MockOIDCAdapter:
    """Return synthetic mock OIDC token issuer for tests."""
    return MockOIDCAdapter(test_settings)


@pytest.fixture
def seeded_tenants(test_settings: Settings, sqlite_engine: Engine) -> SeededTenants:
    """Seed two isolated synthetic tenants (example.invalid addresses only)."""
    session_factory = build_session_factory(sqlite_engine)
    tenant_a_id = uuid.uuid4()
    tenant_b_id = uuid.uuid4()

    admin_a_id = uuid.uuid4()
    coord_a_id = uuid.uuid4()
    admin_b_id = uuid.uuid4()

    m_admin_a_id = uuid.uuid4()
    m_coord_a_id = uuid.uuid4()
    m_admin_b_id = uuid.uuid4()

    session: Session = session_factory()
    try:
        session.add_all(
            [
                Organization(id=tenant_a_id, name="Alpha Freight Synthetic Ltd", status="active"),
                Organization(id=tenant_b_id, name="Beta Logistics Synthetic Ltd", status="active"),
                User(
                    id=admin_a_id,
                    issuer=test_settings.oidc_issuer_url,
                    subject="sub-admin-a",
                    email="admin@alpha.example.invalid",
                    display_name="Alpha Admin",
                ),
                User(
                    id=coord_a_id,
                    issuer=test_settings.oidc_issuer_url,
                    subject="sub-coord-a",
                    email="coord@alpha.example.invalid",
                    display_name="Alpha Coordinator",
                ),
                User(
                    id=admin_b_id,
                    issuer=test_settings.oidc_issuer_url,
                    subject="sub-admin-b",
                    email="admin@beta.example.invalid",
                    display_name="Beta Admin",
                ),
            ]
        )
        session.flush()
        session.add_all(
            [
                Membership(
                    tenant_id=tenant_a_id,
                    id=m_admin_a_id,
                    user_id=admin_a_id,
                    role="tenant_admin",
                    status="active",
                ),
                Membership(
                    tenant_id=tenant_a_id,
                    id=m_coord_a_id,
                    user_id=coord_a_id,
                    role="coordinator",
                    status="active",
                ),
                Membership(
                    tenant_id=tenant_b_id,
                    id=m_admin_b_id,
                    user_id=admin_b_id,
                    role="tenant_admin",
                    status="active",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    return SeededTenants(
        tenant_a_id=tenant_a_id,
        tenant_b_id=tenant_b_id,
        admin_a_user_id=admin_a_id,
        admin_a_membership_id=m_admin_a_id,
        coord_a_user_id=coord_a_id,
        coord_a_membership_id=m_coord_a_id,
        admin_b_user_id=admin_b_id,
        admin_b_membership_id=m_admin_b_id,
    )
