"""Automated verification for G2 synthetic 10k seeder, 25-VU concurrency bench, and DR drill."""

from __future__ import annotations

import asyncio

import pytest
from app.core.config import Settings
from scripts.dr_restore_drill import run_isolated_restore_drill
from scripts.run_g2_concurrent_bench import run_concurrent_load_benchmark
from scripts.seed_g2_load_dataset import (
    ACME_TENANT_ID,
    BETA_TENANT_ID,
    seed_synthetic_dataset,
)
from sqlalchemy import func, select
from sqlalchemy.engine import Engine


def test_tc28_synthetic_seeder_idempotent_and_blocked_outside_local_test(
    sqlite_engine: Engine,
    test_settings: Settings,
) -> None:
    first = seed_synthetic_dataset(sqlite_engine, test_settings, shipments_per_tenant=25)
    assert first == {"shipments_inserted": 50, "tenants_seeded": 2}

    second = seed_synthetic_dataset(sqlite_engine, test_settings, shipments_per_tenant=25)
    assert second == {"shipments_inserted": 0, "tenants_seeded": 2}

    from app.core.database import build_session_factory
    from app.shipments.models import Shipment

    with build_session_factory(sqlite_engine)() as db:
        acme_cnt = db.scalar(
            select(func.count()).select_from(Shipment).where(Shipment.tenant_id == ACME_TENANT_ID)
        )
        beta_cnt = db.scalar(
            select(func.count()).select_from(Shipment).where(Shipment.tenant_id == BETA_TENANT_ID)
        )
        assert acme_cnt == 25
        assert beta_cnt == 25

    from pydantic import SecretStr

    staging_cfg = Settings(
        app_env="staging",
        oidc_mode="oidc",
        model_gateway_mode="disabled",
        secret_key=SecretStr("a" * 32),
        webhook_signing_secret=SecretStr("b" * 32),
        s3_secret_key=SecretStr("c" * 32),
    )
    with pytest.raises(RuntimeError):
        seed_synthetic_dataset(sqlite_engine, staging_cfg, shipments_per_tenant=5)


def test_tc28_concurrent_25vu_load_meets_latency_and_error_slo() -> None:
    report = asyncio.run(
        run_concurrent_load_benchmark(
            concurrency=25,
            requests_per_worker=4,
            shipments_per_tenant=500,
            target_p95_ms=500.0,
        )
    )
    assert report["passed"] is True
    assert report["errors"] == 0
    assert float(str(report["p95_ms"])) <= 500.0


def test_tc30_isolated_dr_restore_reapplies_deletion_tombstones_within_rto() -> None:
    report = run_isolated_restore_drill(max_rto_seconds=14400.0)
    assert report["resurrected_pii_detected_before_reconcile"] is True
    assert report["records_rescrubbed"] == 1
    assert report["verified_rescrubbed"] is True
    assert report["passed"] is True
    assert float(str(report["measured_rto_seconds"])) <= 14400.0
