"""Unit tests for PostgreSQL pool checkin reset hook (SEC-02)."""

from __future__ import annotations

from app.core.config import Settings
from app.core.database import build_engine


class _FakeCursor:
    def __init__(self, log: list[str]) -> None:
        self._log = log

    def execute(self, sql: str) -> None:
        self._log.append(f"execute:{sql}")

    def close(self) -> None:
        self._log.append("cursor.close")


class _FakeDBAPIConn:
    def __init__(self, *, closed: bool = False) -> None:
        self.closed = closed
        self.log: list[str] = []

    def rollback(self) -> None:
        self.log.append("rollback")

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self.log)

    def commit(self) -> None:
        self.log.append("commit")


def test_postgres_pool_checkin_resets_and_commits_to_idle() -> None:
    settings = Settings(
        app_env="test",
        database_url="postgresql+psycopg://u:p@localhost:5432/db",
    )
    engine = build_engine(settings, pool_size=1, max_overflow=0)
    try:
        conn = _FakeDBAPIConn()
        engine.pool.dispatch.checkin(conn, None)
        assert conn.log == ["rollback", "execute:RESET ALL", "cursor.close", "commit"]

        # Invalidated or closed connections must be ignored safely without AttributeError.
        engine.pool.dispatch.checkin(None, None)
        closed_conn = _FakeDBAPIConn(closed=True)
        engine.pool.dispatch.checkin(closed_conn, None)
        assert closed_conn.log == []
    finally:
        engine.dispose()
