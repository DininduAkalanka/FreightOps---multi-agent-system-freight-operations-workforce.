"""Alembic migration integrity tests (revision length <= 32 and PostgreSQL DDL generation)."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from app.core.config import get_settings


def test_alembic_revisions_fit_postgres_varchar32_limit() -> None:
    """PostgreSQL default alembic_version.version_num is VARCHAR(32)."""
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("path_separator", "os")
    cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    script = ScriptDirectory.from_config(cfg)
    revisions = list(script.walk_revisions())
    assert len(revisions) >= 8
    for rev in revisions:
        assert len(rev.revision) <= 32, (
            f"Revision '{rev.revision}' exceeds VARCHAR(32) limit ({len(rev.revision)} chars)"
        )


def test_alembic_postgres_offline_upgrade_and_downgrade_sql(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify full PostgreSQL upgrade and downgrade DDL scripts render cleanly."""
    backend_dir = Path(__file__).resolve().parents[1]
    pg_url = "postgresql+psycopg://owner:synthetic@127.0.0.1:5432/freightops_test"
    monkeypatch.setenv("MIGRATION_DATABASE_URL", pg_url)
    monkeypatch.setenv("DATABASE_URL", pg_url)
    get_settings.cache_clear()
    try:
        cfg_up = Config(str(backend_dir / "alembic.ini"))
        cfg_up.set_main_option("path_separator", "os")
        cfg_up.set_main_option("script_location", str(backend_dir / "migrations"))
        command.upgrade(cfg_up, "head", sql=True)
        up_sql = capsys.readouterr().out
        assert "CREATE TABLE extraction_runs" in up_sql
        assert "CREATE TABLE rate_versions" in up_sql
        assert "CREATE TABLE quote_revisions" in up_sql
        assert "CREATE TABLE approvals" in up_sql
        assert "CREATE TABLE shipments" in up_sql
        assert "CREATE TABLE exceptions" in up_sql
        assert "CREATE TABLE usage_events" in up_sql
        assert "CREATE TABLE privacy_exports" in up_sql
        assert "CREATE TABLE deletion_tombstones" in up_sql
        assert "CREATE EXTENSION IF NOT EXISTS vector" in up_sql
        assert "CREATE TABLE knowledge_documents" in up_sql
        assert "CREATE TABLE knowledge_chunks" in up_sql
        assert "CREATE TABLE outbound_effects" in up_sql
        assert "uq_outbound_effects_active_lock" in up_sql
        assert "CREATE TABLE mail_oauth_connections" in up_sql
        assert "CREATE TABLE tracking_events" in up_sql
        assert "CREATE TABLE invoice_reconciliations" in up_sql
        assert "ck_invoice_reconcile_no_payment" in up_sql
        assert (
            "CREATE UNIQUE INDEX uq_inquiries_tenant_email ON inquiries (tenant_id, email_id) "
            "WHERE email_id IS NOT NULL" in up_sql
        )
        assert "FORCE ROW LEVEL SECURITY" in up_sql

        assert "CREATE POLICY inbound_aliases_webhook_lookup" in up_sql

        cfg_down = Config(str(backend_dir / "alembic.ini"))
        cfg_down.set_main_option("path_separator", "os")
        cfg_down.set_main_option("script_location", str(backend_dir / "migrations"))
        command.downgrade(cfg_down, "0013_inquiry_one_per_email:base", sql=True)
        down_sql = capsys.readouterr().out
        assert "DROP INDEX uq_inquiries_tenant_email" in down_sql
        assert "DROP TABLE invoice_reconciliations" in down_sql
        assert "DROP TABLE tracking_events" in down_sql
        assert "DROP TABLE mail_oauth_connections" in down_sql
        assert "DROP TABLE outbound_effects" in down_sql
        assert "DROP TABLE knowledge_chunks" in down_sql
        assert "DROP TABLE knowledge_documents" in down_sql
        assert "DROP TABLE deletion_tombstones" in down_sql
        assert "DROP TABLE usage_events" in down_sql
        assert "DROP TABLE approvals" in down_sql
        assert "DROP TABLE quote_lines" in down_sql
        assert "DROP TABLE field_evidence" in down_sql
        assert "DROP TABLE extraction_runs" in down_sql
    finally:
        get_settings.cache_clear()
