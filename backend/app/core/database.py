"""Database engine, declarative Base, and parameterized PostgreSQL RLS context helpers."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import Settings


class Base(DeclarativeBase):
    """Shared SQLAlchemy declarative base for all FreightOps AI models."""


def build_engine(
    settings: Settings,
    *,
    url_override: str | None = None,
    pool_size: int | None = None,
    max_overflow: int | None = None,
) -> Engine:
    """Create SQLAlchemy Engine with pre-ping, bounded timeout, and pool reset hooks."""
    target_url = url_override or settings.database_url
    connect_args: dict[str, Any] = {}
    engine_kwargs: dict[str, Any] = {
        "pool_pre_ping": True,
        "future": True,
    }
    if target_url.startswith("postgresql"):
        connect_args["connect_timeout"] = 2
        if pool_size is not None:
            engine_kwargs["pool_size"] = pool_size
        if max_overflow is not None:
            engine_kwargs["max_overflow"] = max_overflow

    engine = create_engine(
        target_url,
        connect_args=connect_args,
        **engine_kwargs,
    )

    if target_url.startswith("postgresql"):

        @event.listens_for(engine, "checkin")
        def _reset_session_on_pool_checkin(dbapi_conn: Any, _conn_record: Any) -> None:
            # Defense-in-depth: clear any session-level GUCs before returning to pool (SEC-02).
            if dbapi_conn is None or getattr(dbapi_conn, "closed", False):
                return
            dbapi_conn.rollback()
            cursor = dbapi_conn.cursor()
            try:
                cursor.execute("RESET ALL")
            finally:
                cursor.close()
            # Commit RESET ALL so the connection stays IDLE (not INTRANS) for pool_pre_ping.
            dbapi_conn.commit()

    return engine


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a typed SQLAlchemy session factory with automatic post-commit RLS rebinding."""
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    if engine.dialect.name == "postgresql":

        @event.listens_for(factory, "after_begin")
        def _rebind_tenant_rls_on_tx_begin(
            session: Session,
            _transaction: Any,
            connection: Any,
        ) -> None:
            tenant_id = session.info.get("current_tenant_id")
            if tenant_id is not None:
                connection.execute(
                    text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
                    {"tenant_id": str(tenant_id)},
                )

    return factory


def set_tenant_rls_context(session: Session, tenant_id: uuid.UUID) -> None:
    """Bind transaction-local tenant_id via parameterized set_config for PostgreSQL RLS."""
    session.info["current_tenant_id"] = tenant_id
    dialect = session.bind.dialect.name if session.bind is not None else ""
    if dialect == "postgresql":
        session.execute(
            text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
            {"tenant_id": str(tenant_id)},
        )


def set_user_lookup_rls_context(session: Session, user_id: uuid.UUID) -> None:
    """Bind transaction-local user_id solely for active-membership discovery (/memberships)."""
    dialect = session.bind.dialect.name if session.bind is not None else ""
    if dialect == "postgresql":
        session.execute(
            text("SELECT set_config('app.current_user_id', :user_id, true)"),
            {"user_id": str(user_id)},
        )
    else:
        session.info["current_user_id"] = user_id


def set_inbound_alias_lookup_rls_context(
    session: Session,
    *,
    alias_address: str,
    provider: str,
    account_id: str,
) -> None:
    """Bind transaction-local alias tuple for signed inbound webhook tenant resolution."""
    dialect = session.bind.dialect.name if session.bind is not None else ""
    if dialect == "postgresql":
        session.execute(
            text(
                "SELECT "
                "set_config('app.lookup_inbound_alias', :alias_address, true), "
                "set_config('app.lookup_inbound_provider', :provider, true), "
                "set_config('app.lookup_inbound_account', :account_id, true)"
            ),
            {
                "alias_address": alias_address,
                "provider": provider,
                "account_id": account_id,
            },
        )
    else:
        session.info["lookup_inbound_alias"] = (alias_address, provider, account_id)


def lock_until_transaction_ends(session: Session, *parts: str) -> None:
    """Let one transaction at a time work on the thing named by ``parts``.

    Call this before reading the state a decision depends on, so a waiting transaction sees
    what the first one saved. The lock ends on commit or rollback; never hold it during a model
    or provider call. Other names never wait, except in the very unlikely case that their
    64-bit keys are equal.
    """
    if session.bind is None or session.bind.dialect.name != "postgresql":
        return
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).digest()
    session.execute(
        text("SELECT pg_advisory_xact_lock(:key)"),
        {"key": int.from_bytes(digest[:8], "big", signed=True)},
    )


def check_database_connectivity(settings: Settings, engine: Engine | None = None) -> bool:
    """Verify PostgreSQL connectivity with a read-only SELECT 1 probe."""
    try:
        target_engine = engine or build_engine(settings)
        with target_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def get_db_session(session_factory: sessionmaker[Session]) -> Generator[Session]:
    """Yield a transactional DB session and close it deterministically."""
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
