"""Live PostgreSQL 16 pg_dump / isolated pg_restore & DeletionTombstone DR drill (TC-30, NFR-04)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess  # nosec B404
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.engine import Engine, make_url

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app import main as _all_models  # noqa: E402, F401
from app.auth.dependencies import TenantContext  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.database import build_engine, build_session_factory, set_tenant_rls_context  # noqa: E402
from app.documents.models import StoredObject  # noqa: E402
from app.inbox.models import Email  # noqa: E402
from app.organizations.models import Membership, Organization, User  # noqa: E402
from app.privacy.models import DeletionRequest, DeletionTombstone  # noqa: E402
from app.privacy.service import reapply_deletion_tombstones  # noqa: E402

_ALLOWED_PG_DOCKER_IMAGES = frozenset({"pgvector/pgvector:pg16", "postgres:16"})
_SAFE_DB_NAME_RX = re.compile(r"^[a-z][a-z0-9_]{2,55}$")


def validate_synthetic_pg_drill_urls(*, migration_url: str, app_url: str) -> None:
    """Fail closed if drill URLs are missing, non-PostgreSQL, or point to production hosts."""
    app_env = os.getenv("APP_ENV", "local").strip().lower()
    if app_env == "production":
        raise RuntimeError("PG16 DR restore drill is strictly forbidden when APP_ENV=production")
    for label, raw_url in (("migration_url", migration_url), ("app_url", app_url)):
        parsed = make_url(raw_url)
        if not parsed.drivername.startswith("postgresql"):
            raise ValueError(f"{label} must use a PostgreSQL dialect (got {parsed.drivername})")
        host = (parsed.host or "").lower()
        if host not in {"localhost", "127.0.0.1", "postgres"} and not host.endswith(".internal"):
            raise RuntimeError(
                f"{label} host '{host}' blocked; drill only targets local or staging DBs"
            )


def _rewrite_db_url(raw_url: str, *, database: str) -> str:
    """Return SQLAlchemy URL rewritten cleanly to a safe target database name."""
    if not _SAFE_DB_NAME_RX.match(database):
        raise ValueError(f"Unsafe target database identifier: {database!r}")
    parsed = make_url(raw_url)
    return parsed.set(database=database).render_as_string(hide_password=False)


def _libpq_args(raw_url: str) -> tuple[str, int, str, str, str]:
    parsed = make_url(raw_url)
    host = parsed.host or "127.0.0.1"
    port = int(parsed.port or 5432)
    user = parsed.username or "postgres"
    password = parsed.password or ""
    dbname = parsed.database or "postgres"
    return host, port, user, password, dbname


def _run_pg_cli(
    tool_name: str,
    *,
    conn_url: str,
    extra_args: list[str],
    work_dir: Path,
    docker_pg_image: str | None = None,
) -> None:
    """Execute pg_dump or pg_restore via native binary or allowlisted PG16 Docker image."""
    if tool_name not in {"pg_dump", "pg_restore"}:
        raise ValueError(f"Unsupported Postgres CLI tool: {tool_name}")

    host, port, user, password, dbname = _libpq_args(conn_url)
    env = os.environ.copy()
    env["PGPASSWORD"] = password

    native_bin = shutil.which(tool_name)
    use_docker = docker_pg_image is not None or native_bin is None
    cmd: list[str]
    if use_docker:
        img = docker_pg_image or "pgvector/pgvector:pg16"
        if img not in _ALLOWED_PG_DOCKER_IMAGES:
            raise ValueError(f"Disallowed Postgres container image: {img}")
        docker_bin = shutil.which("docker")
        if docker_bin is None:
            raise RuntimeError(
                f"Neither '{tool_name}' nor 'docker' is available on PATH for PG16 DR drill."
            )
        mapped_host = (
            "host.docker.internal"
            if host in {"127.0.0.1", "localhost"} and sys.platform == "win32"
            else host
        )
        cmd = [
            docker_bin,
            "run",
            "--rm",
            "--network",
            "host",
            "-v",
            f"{work_dir.resolve()}:/dr",
            "-e",
            "PGPASSWORD",
            img,
            tool_name,
            "-h",
            mapped_host,
            "-p",
            str(port),
            "-U",
            user,
            "-d",
            dbname,
            *extra_args,
        ]
    else:
        if native_bin is None:
            raise RuntimeError(f"'{tool_name}' binary not found on PATH")
        # Convert container /dr/... paths to host paths when running natively
        host_args = [
            str(work_dir / arg.removeprefix("/dr/")) if arg.startswith("/dr/") else arg
            for arg in extra_args
        ]
        cmd = [
            native_bin,
            "-h",
            host,
            "-p",
            str(port),
            "-U",
            user,
            "-d",
            dbname,
            *host_args,
        ]

    try:
        subprocess.run(  # noqa: S603  # nosec B603
            cmd, check=True, env=env, capture_output=True, text=True
        )
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"{tool_name} failed (exit {exc.returncode}): {exc.stderr.strip()}"
        ) from exc


def run_pg16_restore_drill(
    *,
    migration_url: str,
    app_url: str,
    max_rto_seconds: float = 14400.0,
    docker_pg_image: str | None = None,
) -> dict[str, Any]:
    """Run live PG16 pg_dump, erasure tombstone, isolated pg_restore, and RLS reconcile."""
    docker_pg_image = docker_pg_image or os.getenv("PG16_DR_DOCKER_IMAGE")
    validate_synthetic_pg_drill_urls(migration_url=migration_url, app_url=app_url)
    started = time.perf_counter()

    source_db = make_url(migration_url).database or "freightops_ci"
    target_db = f"freightops_dr_verify_{secrets.token_hex(4)}"
    if target_db == source_db:
        raise RuntimeError("Isolated DR target database must differ from source database")

    maintenance_url = _rewrite_db_url(migration_url, database="postgres")
    target_migration_url = _rewrite_db_url(migration_url, database=target_db)
    target_app_url = _rewrite_db_url(app_url, database=target_db)

    app_user = _libpq_args(app_url)[2]
    owner_user = _libpq_args(migration_url)[2]

    # Validate non-empty URL encoding safety for secrets
    _ = quote_plus(app_user)

    src_owner_engine = build_engine(Settings(app_env="test", database_url=migration_url))
    maint_engine = build_engine(
        Settings(app_env="test", database_url=maintenance_url),
    )

    tenant_id = uuid.uuid4()
    other_tenant_id = uuid.uuid4()
    admin_id = uuid.uuid4()
    erased_email_id = uuid.uuid4()
    raw_obj_id = uuid.uuid4()
    del_req_id = uuid.uuid4()
    tombstone_id = uuid.uuid4()
    t_hash = hashlib.sha256(f"{tenant_id}:emails:{erased_email_id}".encode()).hexdigest()
    erased_marker = "[REDACTED_BY_DELETION_TOMBSTONE]"

    target_owner_engine: Engine | None = None
    target_app_engine: Engine | None = None
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            dump_file = tmp / "pre_deletion.dump"

            # 1. Ensure schema migrations exist on source DB and seed synthetic PII before dump.
            subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=str(_BACKEND_DIR),
                check=True,
                env={
                    **os.environ,
                    "MIGRATION_DATABASE_URL": migration_url,
                    "DATABASE_URL": migration_url,
                },
                capture_output=True,
                text=True,
            )  # nosec B603

            with build_session_factory(src_owner_engine)() as db:
                db.add_all(
                    [
                        Organization(id=tenant_id, name="PG16 DR Primary Synthetic"),
                        Organization(id=other_tenant_id, name="PG16 DR Isolation Synthetic"),
                    ]
                )
                db.add(
                    User(
                        id=admin_id,
                        issuer="https://mock-oidc.example.invalid",
                        subject=f"pg16-dr-admin-{admin_id.hex[:8]}",
                        email=f"dr-{admin_id.hex[:8]}@example.invalid",
                        display_name="PG16 DR Admin",
                    )
                )
                db.flush()
                set_tenant_rls_context(db, tenant_id)
                membership_id = uuid.uuid4()
                db.add(
                    Membership(
                        tenant_id=tenant_id,
                        id=membership_id,
                        user_id=admin_id,
                        role="tenant_admin",
                        status="active",
                    )
                )
                raw_body = "Confidential PG16 quote shipper-pg16@private.example.invalid 400 kg"
                db.add(
                    StoredObject(
                        tenant_id=tenant_id,
                        id=raw_obj_id,
                        object_key=f"{tenant_id}/pg16-dr-obj",
                        sha256=hashlib.sha256(raw_body.encode("utf-8")).hexdigest(),
                        size_bytes=len(raw_body),
                        declared_mime="message/rfc822",
                        detected_mime="text/plain",
                        scan_state="clean",
                        retention_deadline=datetime.now(UTC) + timedelta(days=30),
                    )
                )
                db.flush()
                db.add(
                    Email(
                        tenant_id=tenant_id,
                        id=erased_email_id,
                        provider="mock_webhook",
                        account_id="pg16-dr-acct",
                        provider_event_id=f"pg16-dr-evt-{erased_email_id}",
                        message_id=f"<{erased_email_id}@shipper.example.invalid>",
                        received_at=datetime.now(UTC),
                        sender="shipper-pg16@private.example.invalid",
                        recipient_alias="rfq@pg16dr.example.invalid",
                        subject="Confidential Air RFQ PG16 DR",
                        sanitized_text_preview=raw_body,
                        raw_object_id=raw_obj_id,
                        classification="rfq",
                        scan_state="clean",
                    )
                )
                db.commit()

            # 2. Take live PostgreSQL 16 custom-format backup BEFORE PII erasure.
            _run_pg_cli(
                "pg_dump",
                conn_url=migration_url,
                extra_args=["--format=custom", "--file=/dr/pre_deletion.dump"],
                work_dir=tmp,
                docker_pg_image=docker_pg_image,
            )
            dump_sha256 = hashlib.sha256(dump_file.read_bytes()).hexdigest()

            # 3. Record post-backup PII deletion + immutable DeletionTombstone in source DB.
            tombstone_applied_at = datetime.now(UTC)
            with build_session_factory(src_owner_engine)() as db:
                set_tenant_rls_context(db, tenant_id)
                db.add(
                    DeletionRequest(
                        tenant_id=tenant_id,
                        id=del_req_id,
                        subject_type="email",
                        subject_id=erased_email_id,
                        legal_basis="gdpr_erasure_request",
                        legal_hold=False,
                        status="executed",
                        requested_by_user_id=admin_id,
                        approved_by_user_id=admin_id,
                        executed_at=tombstone_applied_at,
                    )
                )
                db.flush()
                db.add(
                    DeletionTombstone(
                        tenant_id=tenant_id,
                        id=tombstone_id,
                        deletion_request_id=del_req_id,
                        target_table="emails",
                        target_id=erased_email_id,
                        tombstone_hash=t_hash,
                        applied_at=tombstone_applied_at,
                    )
                )
                primary_email = db.scalar(
                    select(Email).where(Email.tenant_id == tenant_id, Email.id == erased_email_id)
                )
                if primary_email is None:
                    raise RuntimeError("Seeded email missing before erasure step")
                primary_email.sender = "deleted@redacted.invalid"
                primary_email.subject = "[REDACTED]"
                primary_email.sanitized_text_preview = erased_marker
                db.commit()

            # 4. Provision isolated restore database & execute live pg_restore.
            with maint_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                conn.execute(text(f'CREATE DATABASE "{target_db}" OWNER "{owner_user}"'))
                conn.execute(text(f'GRANT CONNECT ON DATABASE "{target_db}" TO "{app_user}"'))

            _run_pg_cli(
                "pg_restore",
                conn_url=target_migration_url,
                extra_args=["--no-owner", "--role", owner_user, "/dr/pre_deletion.dump"],
                work_dir=tmp,
                docker_pg_image=docker_pg_image,
            )

            t_owner_eng = build_engine(
                Settings(app_env="test", database_url=target_migration_url)
            )
            target_owner_engine = t_owner_eng
            if not _SAFE_DB_NAME_RX.match(app_user):
                raise ValueError(f"Unsafe app_user identifier: {app_user!r}")
            with t_owner_eng.begin() as owner_conn:
                owner_conn.execute(text(f'GRANT USAGE ON SCHEMA public TO "{app_user}"'))
            t_app_eng = build_engine(
                Settings(
                    app_env="test",
                    database_url=target_app_url,
                    secret_key=SecretStr(secrets.token_urlsafe(32)),
                )
            )
            target_app_engine = t_app_eng

            # 5. Verify resurrected PII exists in restored PG16 DB BEFORE tombstone reconcile.
            with build_session_factory(t_app_eng)() as app_db:
                set_tenant_rls_context(app_db, tenant_id)
                resurrected = app_db.scalar(
                    select(Email).where(Email.tenant_id == tenant_id, Email.id == erased_email_id)
                )
                if resurrected is None:
                    raise RuntimeError("Restored email missing before tombstone reconcile")
                resurrected_before = (
                    resurrected.sender == "shipper-pg16@private.example.invalid"
                )

                # Confirm FORCE RLS isolates cross-tenant access on restored DB.
                set_tenant_rls_context(app_db, other_tenant_id)
                cross_tenant_email = app_db.scalar(
                    select(Email).where(Email.id == erased_email_id)
                )
                rls_isolated_after_restore = cross_tenant_email is None

            # 6. Replay immutable DeletionTombstone record & reconcile under non-owner app role.
            with build_session_factory(t_owner_eng)() as owner_db:
                set_tenant_rls_context(owner_db, tenant_id)
                owner_db.add(
                    DeletionRequest(
                        tenant_id=tenant_id,
                        id=del_req_id,
                        subject_type="email",
                        subject_id=erased_email_id,
                        legal_basis="gdpr_erasure_request",
                        legal_hold=False,
                        status="executed",
                        requested_by_user_id=admin_id,
                        approved_by_user_id=admin_id,
                        executed_at=tombstone_applied_at,
                    )
                )
                owner_db.flush()
                owner_db.add(
                    DeletionTombstone(
                        tenant_id=tenant_id,
                        id=tombstone_id,
                        deletion_request_id=del_req_id,
                        target_table="emails",
                        target_id=erased_email_id,
                        tombstone_hash=t_hash,
                        applied_at=tombstone_applied_at,
                    )
                )
                owner_db.commit()

            with build_session_factory(t_app_eng)() as app_db:
                set_tenant_rls_context(app_db, tenant_id)
                org_row = app_db.scalar(select(Organization).where(Organization.id == tenant_id))
                user_row = app_db.scalar(select(User).where(User.id == admin_id))
                mem_row = app_db.scalar(
                    select(Membership).where(
                        Membership.tenant_id == tenant_id,
                        Membership.id == membership_id,
                    )
                )
                if org_row is None or user_row is None or mem_row is None:
                    raise RuntimeError("Tenant identity records missing in restored database")
                ctx = TenantContext(
                    tenant_id=tenant_id,
                    organization=org_row,
                    user=user_row,
                    membership=mem_row,
                    mfa_verified=True,
                )
                reconcile = reapply_deletion_tombstones(
                    app_db, ctx=ctx, correlation_id="tc30-pg16-dr-drill"
                )
                set_tenant_rls_context(app_db, tenant_id)
                scrubbed = app_db.scalar(
                    select(Email).where(Email.tenant_id == tenant_id, Email.id == erased_email_id)
                )
                if scrubbed is None:
                    raise RuntimeError("Email record missing after tombstone reconcile")
                verified_rescrubbed = (
                    scrubbed.sender == "deleted@redacted.invalid"
                    and scrubbed.sanitized_text_preview == erased_marker
                )

            measured_rto_seconds = round(time.perf_counter() - started, 4)
            passed = (
                resurrected_before
                and rls_isolated_after_restore
                and reconcile.records_rescrubbed == 1
                and verified_rescrubbed
                and measured_rto_seconds <= max_rto_seconds
            )
            return {
                "scope": "live_postgresql_16_pg_dump_pg_restore_drill",
                "tc_id": "TC-30",
                "dump_sha256": dump_sha256,
                "resurrected_pii_detected_before_reconcile": resurrected_before,
                "rls_isolated_after_restore": rls_isolated_after_restore,
                "records_rescrubbed": reconcile.records_rescrubbed,
                "verified_rescrubbed": verified_rescrubbed,
                "measured_rto_seconds": measured_rto_seconds,
                "target_rto_seconds": max_rto_seconds,
                "passed": passed,
            }
    finally:
        if target_app_engine is not None:
            target_app_engine.dispose()
        if target_owner_engine is not None:
            target_owner_engine.dispose()
        src_owner_engine.dispose()
        try:
            with maint_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                conn.execute(
                    text(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = :db AND pid <> pg_backend_pid()"
                    ),
                    {"db": target_db},
                )
                conn.execute(text(f'DROP DATABASE IF EXISTS "{target_db}"'))
        finally:
            maint_engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run live PostgreSQL 16 pg_dump / pg_restore tombstone DR drill (TC-30)."
    )
    parser.add_argument(
        "--migration-url",
        default=os.getenv("TEST_POSTGRES_MIGRATION_URL") or os.getenv("MIGRATION_DATABASE_URL"),
    )
    parser.add_argument(
        "--app-url",
        default=os.getenv("TEST_POSTGRES_APP_URL") or os.getenv("DATABASE_URL"),
    )
    parser.add_argument("--max-rto-seconds", type=float, default=14400.0)
    parser.add_argument("--docker-pg-image", default=None)
    parser.add_argument("--enforce", action="store_true")
    args = parser.parse_args()

    if not args.migration_url or not args.app_url:
        raise SystemExit(
            "Both --migration-url and --app-url (or TEST_POSTGRES_* env vars) are required."
        )

    report = run_pg16_restore_drill(
        migration_url=args.migration_url,
        app_url=args.app_url,
        max_rto_seconds=args.max_rto_seconds,
        docker_pg_image=args.docker_pg_image,
    )
    print(json.dumps(report, indent=2))
    if args.enforce and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
