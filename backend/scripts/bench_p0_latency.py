"""Deterministic local ASGI synthetic P0 latency baseline (NFR-01 / TC-28 pre-staging).

Note: Measures single-process in-memory ASGI latency over synthetic fixtures only.
Does NOT replace multi-user managed staging `k6` load testing (required for G2).
"""

from __future__ import annotations

import json
import secrets
import sys
import tempfile
import time
import uuid
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.auth.mock_oidc import MockOIDCAdapter  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.database import Base, build_session_factory  # noqa: E402
from app.main import create_app  # noqa: E402
from app.organizations.models import Membership, Organization, User  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import SecretStr  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402


def _percentile(samples: list[float], pct: float) -> float:
    if not samples:
        return 0.0
    ordered = sorted(samples)
    idx = min(len(ordered) - 1, max(0, round((pct / 100.0) * (len(ordered) - 1))))
    return round(ordered[idx], 2)


def main() -> int:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)

    with tempfile.TemporaryDirectory() as tmpdir:
        settings = Settings(
            app_env="test",
            log_level="WARNING",
            oidc_mode="mock",
            model_gateway_mode="mock",
            quarantine_storage_dir=tmpdir,
            secret_key=SecretStr(secrets.token_urlsafe(32)),
        )
        oidc = MockOIDCAdapter(settings)
        tenant_id = uuid.uuid4()
        admin_user_id = uuid.uuid4()
        coord_user_id = uuid.uuid4()
        with build_session_factory(engine)() as db:
            db.add(Organization(id=tenant_id, name="Synthetic Bench Org"))
            db.add_all(
                [
                    User(
                        id=admin_user_id,
                        issuer="https://mock-oidc.example.invalid",
                        subject="bench-admin",
                        email="bench-admin@example.invalid",
                        display_name="Bench Admin",
                    ),
                    User(
                        id=coord_user_id,
                        issuer="https://mock-oidc.example.invalid",
                        subject="bench-coord",
                        email="bench-coord@example.invalid",
                        display_name="Bench Coordinator",
                    ),
                ]
            )
            db.flush()
            db.add_all(
                [
                    Membership(
                        tenant_id=tenant_id,
                        id=uuid.uuid4(),
                        user_id=admin_user_id,
                        role="tenant_admin",
                    ),
                    Membership(
                        tenant_id=tenant_id,
                        id=uuid.uuid4(),
                        user_id=coord_user_id,
                        role="coordinator",
                    ),
                ]
            )
            db.commit()

        app = create_app(settings=settings, engine=engine)
        admin_token = oidc.issue_mock_token(
            subject="bench-admin",
            email="bench-admin@example.invalid",
            display_name="Bench Admin",
            mfa_verified=True,
        )
        coord_token = oidc.issue_mock_token(
            subject="bench-coord",
            email="bench-coord@example.invalid",
            display_name="Bench Coordinator",
            mfa_verified=True,
        )
        admin_headers = {
            "Authorization": f"Bearer {admin_token}",
            "X-Tenant-ID": str(tenant_id),
        }
        coord_headers = {
            "Authorization": f"Bearer {coord_token}",
            "X-Tenant-ID": str(tenant_id),
        }

        routes: list[tuple[str, str, dict[str, str] | None]] = [
            ("GET", "/healthz", None),
            ("GET", "/api/v1/inquiries", coord_headers),
            ("GET", "/api/v1/customers", coord_headers),
            ("GET", "/api/v1/metrics", coord_headers),
            ("GET", "/api/v1/exports", admin_headers),
        ]

        iterations = 40
        report: dict[str, dict[str, float | int]] = {}
        total_errors = 0
        with TestClient(app) as client:
            for method, path, req_headers in routes:
                latencies_ms: list[float] = []
                errors = 0
                for _ in range(iterations):
                    start = time.perf_counter()
                    resp = client.request(method, path, headers=req_headers or {})
                    latencies_ms.append((time.perf_counter() - start) * 1000.0)
                    if resp.status_code >= 400:
                        errors += 1
                total_errors += errors
                report[f"{method} {path}"] = {
                    "samples": iterations,
                    "errors": errors,
                    "p50_ms": _percentile(latencies_ms, 50.0),
                    "p95_ms": _percentile(latencies_ms, 95.0),
                    "max_ms": round(max(latencies_ms), 2),
                }

        output = {
            "scope": "synthetic_inprocess_single_worker",
            "note": "Pre-staging local baseline only; not multi-user k6 staging load test.",
            "target_p95_ms": 500.0,
            "endpoints": report,
        }
        print(json.dumps(output, indent=2))

    engine.dispose()
    return 1 if total_errors > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
