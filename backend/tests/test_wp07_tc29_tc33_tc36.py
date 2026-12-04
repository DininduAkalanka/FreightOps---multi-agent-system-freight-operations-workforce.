"""WP-07 verification for TC-29 (AI SLA/budget), TC-33 (IaC/secrets), and TC-36 (alerts)."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import yaml
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.logging import StructuredJsonFormatter
from app.main import create_app
from fastapi.testclient import TestClient
from pydantic import SecretStr
from scripts.bench_tc29_ai_budget import run_tc29_ai_budget_benchmark
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants

_REPO_ROOT = Path(__file__).resolve().parents[2]
_TERRAFORM_DIR = _REPO_ROOT / "infrastructure" / "terraform"
_ALERTS_FILE = _REPO_ROOT / "infrastructure" / "observability" / "alerts.yml"


def test_tc29_ai_latency_accuracy_cost_and_budget_cutoff() -> None:
    report = run_tc29_ai_budget_benchmark(target_p95_seconds=30.0, monthly_ai_limit=3)
    assert report["passed"] is True
    assert float(str(report["p95_seconds"])) <= 30.0
    assert float(str(report["critical_field_exact_match"])) >= 0.98
    assert float(str(report["evidence_validity_rate"])) >= 0.99
    assert report["prompt_injection_violations"] == 0
    assert int(str(report["total_input_tokens"])) > 0
    assert int(str(report["total_output_tokens"])) > 0
    assert report["dedup_verified"] is True
    assert report["quota_exceeded_blocked_429"] is True
    assert report["manual_fallback_status"] == 201


def test_tc33_terraform_baseline_enforces_encryption_privacy_and_no_plain_secrets() -> None:
    main_tf = (_TERRAFORM_DIR / "main.tf").read_text(encoding="utf-8")
    vars_tf = (_TERRAFORM_DIR / "variables.tf").read_text(encoding="utf-8")
    outputs_tf = (_TERRAFORM_DIR / "outputs.tf").read_text(encoding="utf-8")

    # S3 Quarantine public access block & KMS encryption + TLS-only policy (SEC-04)
    for flag in (
        "block_public_acls",
        "block_public_policy",
        "ignore_public_acls",
        "restrict_public_buckets",
    ):
        assert re.search(rf"{flag}\s*=\s*true", main_tf), f"Missing S3 {flag}=true"
    assert 'sse_algorithm     = "aws:kms"' in main_tf
    assert '"aws:SecureTransport" = "false"' in main_tf

    # RDS PostgreSQL 16 private, encrypted, backed up, deletion-protected (SEC-02/03, NFR-04)
    assert 'engine_version                      = "16.4"' in main_tf
    assert "publicly_accessible                 = false" in main_tf
    assert "storage_encrypted                   = true" in main_tf
    assert "deletion_protection                 = true" in main_tf
    assert "manage_master_user_password         = true" in main_tf

    # ECR immutability & scan on push + KMS rotation (SEC-11)
    assert 'image_tag_mutability = "IMMUTABLE"' in main_tf
    assert "scan_on_push = true" in main_tf
    assert "enable_key_rotation     = true" in main_tf

    # Human G2/G4 gate defaults closed in variables & outputs contain zero plaintext secrets
    assert re.search(
        r'variable "human_gate_approval"[\s\S]*?default\s*=\s*false', vars_tf
    )
    assert "sensitive   = true" in outputs_tf
    assert "password" not in outputs_tf.lower()
    assert "secret_key" not in outputs_tf.lower()


def test_tc33_runtime_logger_redacts_secrets_and_bearer_tokens() -> None:
    formatter = StructuredJsonFormatter(service_name="freightops-api", environment="test")
    record = logging.LogRecord(
        name="freightops.security",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=(
            "Authorization: Bearer super_secret_token_abc123 "
            "password=real_pw_123 api_key=sk_live_987654"
        ),
        args=(),
        exc_info=None,
    )
    formatted = formatter.format(record)
    assert "super_secret_token_abc123" not in formatted
    assert "real_pw_123" not in formatted
    assert "sk_live_987654" not in formatted


def test_tc36_observability_alerts_and_kill_switch_manual_continuity(
    tmp_path: Path,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    parsed = yaml.safe_load(_ALERTS_FILE.read_text(encoding="utf-8"))
    groups = parsed["groups"]
    alert_names = {rule["alert"] for group in groups for rule in group["rules"]}
    assert {
        "FreightOpsHigh5xxErrorRate",
        "FreightOpsApiP95LatencyBreach",
        "FreightOpsAiGatewayLatencyBreach",
        "FreightOpsAiTenantBudgetSurge80Pct",
        "FreightOpsAiKillSwitchActive",
        "FreightOpsQuarantineMalwareSpike",
        "FreightOpsOutboxDlqBacklog",
        "FreightOpsDbPoolSaturation",
    }.issubset(alert_names)

    kill_settings = Settings(
        app_env="test",
        oidc_mode="mock",
        model_gateway_mode="mock",
        ai_kill_switch_enabled=True,
        allow_synthetic_seed=False,
        quarantine_storage_dir=str(tmp_path),
        secret_key=SecretStr("kill-switch-test-secret-key-at-least-32b"),
    )
    app = create_app(settings=kill_settings, engine=sqlite_engine)
    oidc = MockOIDCAdapter(kill_settings)
    tok = oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Coord Alpha",
        mfa_verified=True,
    )
    with TestClient(app) as client:
        res = client.post(
            "/api/v1/inquiries",
            headers={
                "Authorization": f"Bearer {tok}",
                "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
            },
            json={
                "mode": "ocean",
                "origin_namespace": "UNLOCODE",
                "origin_code": "CNSHA",
                "destination_namespace": "UNLOCODE",
                "destination_code": "USLAX",
                "gross_weight": "1200",
                "weight_unit": "kg",
                "classification_reason": (
                    "TC-36 manual workflow continuity while AI kill switch active"
                ),
            },
        )
        assert res.status_code == 201
        assert res.json()["revisions"][0]["source_kind"] == "manual_fallback"
