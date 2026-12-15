"""FR-01: simultaneous first requests from a new person create one user and all succeed."""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.database import Base, build_engine
from app.main import create_app
from app.organizations.models import User
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session


def _headers(settings: Settings, subject: str) -> dict[str, str]:
    token = MockOIDCAdapter(settings).issue_mock_token(
        subject=subject, email=f"{subject}@acme.example.invalid", display_name="New Person"
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize(("status", "expected"), [("active", 200), ("disabled", 403)])
def test_request_that_loses_the_race_uses_the_user_already_created(
    test_settings: Settings, tmp_path: Path, status: str, expected: int
) -> None:
    # A file database gives the competing request its own connection and transaction.
    engine = create_engine(f"sqlite+pysqlite:///{(tmp_path / 'race.db').as_posix()}")
    Base.metadata.create_all(engine)
    app = create_app(test_settings, engine=engine)
    rival_ids: list[uuid.UUID] = []

    @event.listens_for(app.state.session_factory, "before_flush")
    def create_same_user_first(session: Session, *_: Any) -> None:
        pending = next((row for row in session.new if isinstance(row, User)), None)
        if pending is None or rival_ids:
            return
        rival_ids.append(uuid.uuid4())
        with Session(engine) as rival:
            rival.add(
                User(
                    id=rival_ids[0],
                    issuer=pending.issuer,
                    subject=pending.subject,
                    email=pending.email,
                    display_name=pending.display_name,
                    status=status,
                )
            )
            rival.commit()

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/v1/me", headers=_headers(test_settings, "race-person"))

    assert len(rival_ids) == 1
    assert response.status_code == expected, response.text
    if expected == 200:
        assert response.json()["user_id"] == str(rival_ids[0])
    else:
        assert response.json()["code"] == "USER_INACTIVE"
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(User)) == 1
    engine.dispose()


@pytest.mark.postgres_rls
@pytest.mark.skipif(
    not (os.getenv("TEST_POSTGRES_MIGRATION_URL") and os.getenv("TEST_POSTGRES_APP_URL")),
    reason="needs a live PostgreSQL 16",
)
def test_parallel_first_requests_all_succeed_on_postgres(test_settings: Settings) -> None:
    subprocess.run(  # noqa: S603 - fixed local command
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=Path(__file__).resolve().parents[1],
        env={
            **os.environ,
            "MIGRATION_DATABASE_URL": os.environ["TEST_POSTGRES_MIGRATION_URL"],
            "DATABASE_URL": os.environ["TEST_POSTGRES_APP_URL"],
        },
        check=True,
    )
    engine = build_engine(test_settings, url_override=os.environ["TEST_POSTGRES_APP_URL"])
    app = create_app(test_settings, engine=engine)
    workers = 4
    with (
        TestClient(app, raise_server_exceptions=False) as client,
        ThreadPoolExecutor(workers) as pool,
    ):
        for _ in range(10):
            headers = _headers(test_settings, f"race-{uuid.uuid4().hex}")
            barrier = Barrier(workers)

            def first_request(
                _: int, barrier: Barrier = barrier, headers: dict[str, str] = headers
            ) -> tuple[int, str | None]:
                barrier.wait(timeout=10)
                response = client.get("/api/v1/me", headers=headers)
                return response.status_code, response.json().get("user_id")

            results = list(pool.map(first_request, range(workers)))
            assert [code for code, _ in results] == [200] * workers
            assert len({user_id for _, user_id in results}) == 1
    engine.dispose()
