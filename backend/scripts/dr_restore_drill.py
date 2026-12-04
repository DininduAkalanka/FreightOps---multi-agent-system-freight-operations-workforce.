"""Automated Backup, Isolated Restore & Deletion Tombstone Reconcile DR Drill (TC-30, NFR-04)."""

from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import SecretStr
from sqlalchemy import create_engine, select

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app import main as _all_models  # noqa: E402, F401
from app.auth.dependencies import TenantContext  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.database import Base, build_session_factory, set_tenant_rls_context  # noqa: E402
from app.documents.models import StoredObject  # noqa: E402
from app.inbox.models import Email  # noqa: E402
from app.organizations.models import Membership, Organization, User  # noqa: E402
from app.privacy.models import DeletionRequest, DeletionTombstone  # noqa: E402
from app.privacy.service import reapply_deletion_tombstones  # noqa: E402


def run_isolated_restore_drill(*, max_rto_seconds: float = 14400.0) -> dict[str, object]:
    """Execute backup, erasure, isolated restore, tombstone reconcile & timing check."""
    started = time.perf_counter()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        primary_path = tmp / "primary.db"
        backup_path = tmp / "pre_deletion_backup.db"
        restored_path = tmp / "isolated_restored.db"

        tenant_id = uuid.uuid4()
        admin_id = uuid.uuid4()
        membership_id = uuid.uuid4()
        erased_email_id = uuid.uuid4()
        raw_obj_id = uuid.uuid4()
        del_req_id = uuid.uuid4()
        tombstone_id = uuid.uuid4()
        t_hash = hashlib.sha256(f"{tenant_id}:emails:{erased_email_id}".encode()).hexdigest()
        erased_marker = "[REDACTED_BY_DELETION_TOMBSTONE]"

        primary_engine = create_engine(f"sqlite+pysqlite:///{primary_path}", future=True)
        try:
            Base.metadata.create_all(primary_engine)
            with build_session_factory(primary_engine)() as db:
                db.add(Organization(id=tenant_id, name="DR Drill Freight Synthetic"))
                db.add(
                    User(
                        id=admin_id,
                        issuer="https://mock-oidc.example.invalid",
                        subject="dr-admin",
                        email="dr-admin@example.invalid",
                        display_name="DR Admin",
                    )
                )
                db.flush()
                db.add(
                    Membership(
                        tenant_id=tenant_id,
                        id=membership_id,
                        user_id=admin_id,
                        role="tenant_admin",
                        status="active",
                    )
                )
                raw_body = "Sensitive customer shipper@private.invalid rate inquiry 500 kg"
                db.add(
                    StoredObject(
                        tenant_id=tenant_id,
                        id=raw_obj_id,
                        object_key=f"{tenant_id}/dr-obj",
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
                        account_id="dr-acct",
                        provider_event_id="dr-evt-1",
                        message_id="<dr-1@example.invalid>",
                        received_at=datetime.now(UTC),
                        sender="sensitive-shipper@example.invalid",
                        recipient_alias="rfq@dr.example.invalid",
                        subject="Confidential Cargo Spec",
                        sanitized_text_preview=raw_body,
                        raw_object_id=raw_obj_id,
                        classification="rfq",
                        scan_state="clean",
                    )
                )
                db.commit()

            # Step 1: Take clean pre-deletion backup (SQLite online backup API)
            src_conn = sqlite3.connect(primary_path)
            dst_conn = sqlite3.connect(backup_path)
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()
            backup_sha256 = hashlib.sha256(backup_path.read_bytes()).hexdigest()

            # Step 2: Erasure executed AFTER backup -> request + tombstone saved in ledger
            with build_session_factory(primary_engine)() as db:
                row = db.scalar(
                    select(Email).where(Email.tenant_id == tenant_id, Email.id == erased_email_id)
                )
                if row is None:
                    raise RuntimeError("Seeded email missing prior to deletion simulation")
                row.sender = "deleted@redacted.invalid"
                row.subject = "[REDACTED]"
                row.sanitized_text_preview = erased_marker
                del_req = DeletionRequest(
                    tenant_id=tenant_id,
                    id=del_req_id,
                    subject_type="email",
                    subject_id=erased_email_id,
                    legal_basis="gdpr_erasure_request",
                    legal_hold=False,
                    status="executed",
                    requested_by_user_id=admin_id,
                    approved_by_user_id=admin_id,
                    executed_at=datetime.now(UTC),
                )
                tomb = DeletionTombstone(
                    tenant_id=tenant_id,
                    id=tombstone_id,
                    deletion_request_id=del_req_id,
                    target_table="emails",
                    target_id=erased_email_id,
                    tombstone_hash=t_hash,
                )
                db.add_all([del_req, tomb])
                db.commit()
        finally:
            primary_engine.dispose()

        # Step 3: Restore pre-deletion backup into an isolated DB & replay deletion ledger
        shutil.copy2(backup_path, restored_path)
        restored_engine = create_engine(f"sqlite+pysqlite:///{restored_path}", future=True)
        try:
            Settings(app_env="test", secret_key=SecretStr(secrets.token_urlsafe(32)))

            with build_session_factory(restored_engine)() as rdb:
                set_tenant_rls_context(rdb, tenant_id)
                pre_reconcile = rdb.scalar(
                    select(Email).where(Email.tenant_id == tenant_id, Email.id == erased_email_id)
                )
                resurrected_detected = (
                    pre_reconcile is not None and pre_reconcile.sender != erased_marker
                )

                org_row = rdb.scalar(select(Organization).where(Organization.id == tenant_id))
                user_row = rdb.scalar(select(User).where(User.id == admin_id))
                mem_row = rdb.scalar(
                    select(Membership).where(
                        Membership.tenant_id == tenant_id, Membership.id == membership_id
                    )
                )
                if org_row is None or user_row is None or mem_row is None:
                    raise RuntimeError("Restored DB missing core tenant identity records")

                if (
                    rdb.scalar(
                        select(DeletionRequest).where(
                            DeletionRequest.tenant_id == tenant_id,
                            DeletionRequest.id == del_req_id,
                        )
                    )
                    is None
                ):
                    rdb.add(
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
                            executed_at=datetime.now(UTC),
                        )
                    )
                    rdb.flush()

                if (
                    rdb.scalar(
                        select(DeletionTombstone).where(
                            DeletionTombstone.tenant_id == tenant_id,
                            DeletionTombstone.id == tombstone_id,
                        )
                    )
                    is None
                ):
                    rdb.add(
                        DeletionTombstone(
                            tenant_id=tenant_id,
                            id=tombstone_id,
                            deletion_request_id=del_req_id,
                            target_table="emails",
                            target_id=erased_email_id,
                            tombstone_hash=t_hash,
                        )
                    )
                    rdb.flush()

                ctx = TenantContext(
                    tenant_id=tenant_id,
                    organization=org_row,
                    user=user_row,
                    membership=mem_row,
                    mfa_verified=True,
                )
                reconcile_out = reapply_deletion_tombstones(
                    rdb,
                    ctx=ctx,
                    correlation_id="dr-drill-tc30",
                )
                post_reconcile = rdb.scalar(
                    select(Email).where(Email.tenant_id == tenant_id, Email.id == erased_email_id)
                )
                verified_scrubbed = (
                    post_reconcile is not None
                    and post_reconcile.sender == "deleted@redacted.invalid"
                    and post_reconcile.subject == "[REDACTED]"
                    and post_reconcile.sanitized_text_preview == erased_marker
                )
        finally:
            restored_engine.dispose()

    elapsed_s = round(time.perf_counter() - started, 4)
    passed = (
        resurrected_detected
        and reconcile_out.records_rescrubbed >= 1
        and verified_scrubbed
        and elapsed_s <= max_rto_seconds
    )

    return {
        "scope": "synthetic_isolated_backup_restore_drill",
        "tc_id": "TC-30",
        "backup_sha256": backup_sha256,
        "resurrected_pii_detected_before_reconcile": resurrected_detected,
        "tombstones_checked": reconcile_out.tombstones_checked,
        "records_rescrubbed": reconcile_out.records_rescrubbed,
        "verified_rescrubbed": verified_scrubbed,
        "measured_rto_seconds": elapsed_s,
        "target_rto_seconds": max_rto_seconds,
        "passed": passed,
    }


def run_postgres_dump_restore_drill(
    *, source_pg_url: str, target_pg_url: str
) -> dict[str, object]:
    """Execute live PostgreSQL pg_dump -> isolated psql restore check (for G2 staging ops)."""
    for label, dsn in (("source", source_pg_url), ("target", target_pg_url)):
        if not dsn.startswith(("postgresql://", "postgres://")):
            raise ValueError(f"{label}_pg_url must be a postgresql:// DSN")

    pg_dump_bin = shutil.which("pg_dump")
    psql_bin = shutil.which("psql")
    if not pg_dump_bin or not psql_bin:
        raise FileNotFoundError("pg_dump and psql binaries are required for live PostgreSQL DR")

    started = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmpdir:
        dump_file = Path(tmpdir) / "freightops_backup.sql"
        subprocess.run(  # noqa: S603
            [pg_dump_bin, "--clean", "--if-exists", "--file", str(dump_file), source_pg_url],
            check=True,
        )
        subprocess.run(  # noqa: S603
            [psql_bin, "--set", "ON_ERROR_STOP=1", "--file", str(dump_file), target_pg_url],
            check=True,
        )
        dump_sha = hashlib.sha256(dump_file.read_bytes()).hexdigest()
    elapsed_s = round(time.perf_counter() - started, 3)
    return {
        "scope": "live_postgres_pg_dump_restore",
        "dump_sha256": dump_sha,
        "measured_rto_seconds": elapsed_s,
        "passed": elapsed_s <= 14400.0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute backup/restore + tombstone DR drill.")
    parser.add_argument("--source-pg-url", type=str, default=None)
    parser.add_argument("--target-pg-url", type=str, default=None)
    parser.add_argument("--enforce", action="store_true")
    args = parser.parse_args()

    if args.source_pg_url and args.target_pg_url:
        report = run_postgres_dump_restore_drill(
            source_pg_url=args.source_pg_url, target_pg_url=args.target_pg_url
        )
    else:
        report = run_isolated_restore_drill()

    print(json.dumps(report, indent=2))
    if args.enforce and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
