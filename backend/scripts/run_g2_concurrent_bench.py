"""Cross-platform 25-VU concurrent load & 10k-shipment benchmark (TC-28, NFR-01, NFR-02)."""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import sys
import tempfile
import time
from pathlib import Path

import httpx
from pydantic import SecretStr
from sqlalchemy import create_engine, text
from sqlalchemy.pool import QueuePool

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.auth.mock_oidc import MockOIDCAdapter  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.database import Base  # noqa: E402
from app.main import create_app  # noqa: E402

from scripts.seed_g2_load_dataset import (  # noqa: E402
    ACME_TENANT_ID,
    seed_synthetic_dataset,
)


def _percentile(samples: list[float], pct: float) -> float:
    if not samples:
        return 0.0
    ordered = sorted(samples)
    idx = min(len(ordered) - 1, max(0, round((pct / 100.0) * (len(ordered) - 1))))
    return round(ordered[idx], 2)


async def run_concurrent_load_benchmark(
    *,
    concurrency: int = 25,
    requests_per_worker: int = 10,
    shipments_per_tenant: int = 10000,
    target_p95_ms: float = 500.0,
) -> dict[str, object]:
    """Run 25 concurrent virtual users over 10k synthetic shipments/tenant against FastAPI ASGI."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "bench_load.db"
        engine = create_engine(
            f"sqlite+pysqlite:///{db_path}",
            connect_args={"check_same_thread": False, "timeout": 30.0},
            poolclass=QueuePool,
            pool_size=max(10, concurrency),
            max_overflow=10,
            future=True,
        )
        with engine.begin() as conn:
            conn.execute(text("PRAGMA journal_mode=WAL"))
            conn.execute(text("PRAGMA synchronous=NORMAL"))
            conn.execute(text("PRAGMA busy_timeout=10000"))

        Base.metadata.create_all(engine)
        settings = Settings(
            app_env="test",
            log_level="WARNING",
            oidc_mode="mock",
            model_gateway_mode="mock",
            quarantine_storage_dir=tmpdir,
            secret_key=SecretStr(secrets.token_urlsafe(32)),
        )
        seed_info = seed_synthetic_dataset(
            engine, settings, shipments_per_tenant=shipments_per_tenant
        )
        oidc = MockOIDCAdapter(settings)
        coord_tok = oidc.issue_mock_token(
            subject="demo-coord",
            email="coord@acme.example.invalid",
            display_name="Acme Coordinator",
            mfa_verified=True,
        )
        admin_tok = oidc.issue_mock_token(
            subject="demo-admin",
            email="admin@acme.example.invalid",
            display_name="Acme Admin",
            mfa_verified=True,
        )
        app = create_app(settings=settings, engine=engine)
        coord_h = {"Authorization": f"Bearer {coord_tok}", "X-Tenant-ID": str(ACME_TENANT_ID)}
        admin_h = {"Authorization": f"Bearer {admin_tok}", "X-Tenant-ID": str(ACME_TENANT_ID)}

        routes: tuple[tuple[str, dict[str, str]], ...] = (
            ("/health/ready", {}),
            ("/api/v1/inquiries?limit=25", coord_h),
            ("/api/v1/shipments?limit=25", coord_h),
            ("/api/v1/customers?limit=25", coord_h),
            ("/api/v1/metrics", admin_h),
        )

        transport = httpx.ASGITransport(app=app)
        try:
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                # Warm one pass per route so SQLAlchemy query plan caching does not skew tail p95.
                for path, headers in routes:
                    warm_resp = await client.get(path, headers=headers)
                    if warm_resp.status_code != 200:
                        raise RuntimeError(f"Warmup failed on {path}: HTTP {warm_resp.status_code}")

                async def _worker(worker_id: int) -> tuple[list[float], int]:
                    latencies: list[float] = []
                    errors = 0
                    for step in range(requests_per_worker):
                        path, headers = routes[(worker_id + step) % len(routes)]
                        t0 = time.perf_counter()
                        resp = await client.get(path, headers=headers)
                        latencies.append((time.perf_counter() - t0) * 1000.0)
                        if resp.status_code != 200:
                            errors += 1
                    return latencies, errors

                worker_results = await asyncio.gather(
                    *[_worker(i) for i in range(concurrency)]
                )
        finally:
            engine.dispose()

    all_latencies: list[float] = []
    total_errors = 0
    for lats, errs in worker_results:
        all_latencies.extend(lats)
        total_errors += errs

    total_reqs = len(all_latencies)
    error_rate = round(total_errors / total_reqs, 6) if total_reqs else 1.0
    p50_ms = _percentile(all_latencies, 50.0)
    p95_ms = _percentile(all_latencies, 95.0)
    max_ms = round(max(all_latencies), 2) if all_latencies else 0.0
    passed = p95_ms <= target_p95_ms and error_rate < 0.005

    return {
        "scope": "synthetic_inprocess_asgi_25vu_10k_rows",
        "note": (
            "Concurrent ASGI benchmark over 10k seeded shipments/tenant; "
            "run tests/load/tc28_k6_load.js against staging cluster for network-tier G2 validation."
        ),
        "concurrency": concurrency,
        "shipments_seeded": seed_info["shipments_inserted"],
        "total_requests": total_reqs,
        "errors": total_errors,
        "error_rate": error_rate,
        "p50_ms": p50_ms,
        "p95_ms": p95_ms,
        "max_ms": max_ms,
        "target_p95_ms": target_p95_ms,
        "passed": passed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 25-VU concurrent load benchmark (TC-28).")
    parser.add_argument("--concurrency", type=int, default=25)
    parser.add_argument("--requests-per-worker", type=int, default=10)
    parser.add_argument("--shipments-per-tenant", type=int, default=10000)
    parser.add_argument("--target-p95-ms", type=float, default=500.0)
    parser.add_argument("--enforce", action="store_true")
    args = parser.parse_args()

    report = asyncio.run(
        run_concurrent_load_benchmark(
            concurrency=args.concurrency,
            requests_per_worker=args.requests_per_worker,
            shipments_per_tenant=args.shipments_per_tenant,
            target_p95_ms=args.target_p95_ms,
        )
    )
    print(json.dumps(report, indent=2))
    if args.enforce and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
