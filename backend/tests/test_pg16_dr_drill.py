"""TC-30 / SEC-13: PostgreSQL 16 pg_dump/pg_restore DR guardrails and live integration test."""

from __future__ import annotations

import os

import pytest
from scripts.pg16_dr_restore_drill import (
    _rewrite_db_url,
    run_pg16_restore_drill,
    validate_synthetic_pg_drill_urls,
)

MIGRATION_URL = os.getenv("TEST_POSTGRES_MIGRATION_URL")
APP_URL = os.getenv("TEST_POSTGRES_APP_URL")


def test_pg16_dr_drill_blocks_production_and_remote_hosts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(RuntimeError):
        validate_synthetic_pg_drill_urls(
            migration_url="postgresql+psycopg://u:p@localhost:5432/freightops",
            app_url="postgresql+psycopg://a:p@localhost:5432/freightops",
        )

    monkeypatch.setenv("APP_ENV", "test")
    with pytest.raises(RuntimeError):
        validate_synthetic_pg_drill_urls(
            migration_url="postgresql+psycopg://u:p@prod-rds.example.com:5432/freightops",
            app_url="postgresql+psycopg://a:p@localhost:5432/freightops",
        )

    assert (
        _rewrite_db_url(
            "postgresql+psycopg://owner:pw@localhost:5432/freightops_ci",
            database="freightops_dr_verify_abc",
        )
        == "postgresql+psycopg://owner:pw@localhost:5432/freightops_dr_verify_abc"
    )
    with pytest.raises(ValueError):
        _rewrite_db_url(
            "postgresql+psycopg://owner:pw@localhost:5432/freightops_ci",
            database="bad; DROP DATABASE prod;",
        )


@pytest.mark.postgres_rls
@pytest.mark.skipif(
    not (MIGRATION_URL and APP_URL),
    reason="Live PostgreSQL URLs (TEST_POSTGRES_MIGRATION_URL, TEST_POSTGRES_APP_URL) not set",
)
def test_tc30_live_postgres16_pg_dump_restore_and_tombstone_reconcile() -> None:
    assert MIGRATION_URL is not None
    assert APP_URL is not None
    report = run_pg16_restore_drill(
        migration_url=MIGRATION_URL,
        app_url=APP_URL,
        max_rto_seconds=14400.0,
    )
    assert report["resurrected_pii_detected_before_reconcile"] is True
    assert report["rls_isolated_after_restore"] is True
    assert report["records_rescrubbed"] == 1
    assert report["verified_rescrubbed"] is True
    assert report["passed"] is True
    assert float(str(report["measured_rto_seconds"])) <= 14400.0
