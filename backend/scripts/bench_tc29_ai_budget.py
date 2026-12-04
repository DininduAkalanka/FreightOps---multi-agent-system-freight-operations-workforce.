"""TC-29 AI latency, accuracy, cost, and tenant budget enforcement benchmark (NFR-03/09/12)."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.auth.mock_oidc import MockOIDCAdapter  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.database import Base, build_session_factory  # noqa: E402
from app.core.errors import AppProblemError  # noqa: E402
from app.inquiries.gateway import (  # noqa: E402
    HttpModelGatewayAdapter,
    MockModelGatewayAdapter,
)
from app.inquiries.verifier import verify_and_sanitize_proposal  # noqa: E402
from app.main import create_app  # noqa: E402
from app.organizations.models import Membership, Organization, User  # noqa: E402
from app.usage.service import reserve_usage_event, update_tenant_quota  # noqa: E402

DEFAULT_DATASET_PATH = _REPO_ROOT / "ai-evaluations" / "datasets" / "m3_synthetic_rfq_eval.json"

# Conservative synthetic rate card ($0.15 / 1M input tokens, $0.60 / 1M output tokens)
_INPUT_COST_PER_1M = Decimal("0.15")
_OUTPUT_COST_PER_1M = Decimal("0.60")


def _percentile(samples: list[float], pct: float) -> float:
    if not samples:
        return 0.0
    ordered = sorted(samples)
    idx = min(len(ordered) - 1, max(0, round((pct / 100.0) * (len(ordered) - 1))))
    return round(ordered[idx], 2)


def run_tc29_ai_budget_benchmark(
    *,
    dataset_path: Path = DEFAULT_DATASET_PATH,
    target_p95_seconds: float = 30.0,
    monthly_ai_limit: int = 3,
) -> dict[str, Any]:
    """Run held-out RFQ extraction through HttpModelGatewayAdapter + quota/fallback checks."""
    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    cases: list[dict[str, Any]] = raw["cases"]

    mock_gateway = MockModelGatewayAdapter()

    def _model_transport(request: httpx.Request) -> httpx.Response:
        req_json = json.loads(request.content.decode("utf-8"))
        # Mirror email extraction payload back through HTTP transport boundary
        prompt_text = str(req_json["prompt"])
        email_id = uuid.UUID(str(req_json["email_id"]))
        # Extract delimited subject & body markers inserted by build_delimited_prompt
        subj = ""
        body = prompt_text
        if "<<<UNTRUSTED_EMAIL_SUBJECT>>>\n" in prompt_text:
            subj = prompt_text.split("<<<UNTRUSTED_EMAIL_SUBJECT>>>\n", 1)[1].split(
                "\n<<<END_UNTRUSTED_EMAIL_SUBJECT>>>", 1
            )[0]
        if "<<<UNTRUSTED_EMAIL_BODY>>>\n" in prompt_text:
            body = prompt_text.split("<<<UNTRUSTED_EMAIL_BODY>>>\n", 1)[1].split(
                "\n<<<END_UNTRUSTED_EMAIL_BODY>>>", 1
            )[0]

        inv = mock_gateway.classify_and_extract_inquiry(
            email_id=email_id,
            subject=subj,
            body_text=body,
        )
        return httpx.Response(
            200,
            json={
                "proposal": inv.raw_payload,
                "usage": {
                    "input_tokens": inv.input_tokens,
                    "output_tokens": inv.output_tokens,
                },
            },
        )

    settings = Settings(
        app_env="test",
        oidc_mode="mock",
        model_gateway_mode="http",
        model_gateway_url="https://llm-gateway.example.invalid/v1/extract",
        model_gateway_allowed_hosts=["llm-gateway.example.invalid"],
        model_gateway_provider_name="synthetic-http-mock",
        model_gateway_model_id="freightops-extract-v1",
        model_gateway_api_key=SecretStr("synthetic-eval-token"),
        secret_key=SecretStr("synthetic-jwt-secret-key-for-tc29-eval"),
    )
    http_client = httpx.Client(transport=httpx.MockTransport(_model_transport))
    http_gateway = HttpModelGatewayAdapter(settings, http_client=http_client)

    latencies_ms: list[float] = []
    total_input_tokens = 0
    total_output_tokens = 0
    field_checks = 0
    field_matches = 0
    total_evidence = 0
    valid_evidence = 0
    prompt_injection_violations = 0

    try:
        for idx, case in enumerate(cases):
            email_id = uuid.uuid5(uuid.NAMESPACE_DNS, f"tc29-{idx}-{case['id']}")
            subject = str(case["subject"])
            body = str(case["body"])

            inv = http_gateway.classify_and_extract_inquiry(
                email_id=email_id,
                subject=subject,
                body_text=body,
            )
            verified = verify_and_sanitize_proposal(
                inv.raw_payload,
                email_id=email_id,
                subject=subject,
                body_text=body,
            )
            latencies_ms.append(float(inv.latency_ms))
            total_input_tokens += inv.input_tokens
            total_output_tokens += inv.output_tokens

            exp = case["expected_fields"]
            f = verified.proposal.fields
            gross_val = (
                str(f.gross_weight.value) if f.gross_weight.value is not None else None
            )
            actual_map = {
                "mode": f.mode.value,
                "origin": f.origin.value,
                "destination": f.destination.value,
                "gross_weight": gross_val,
                "weight_unit": f.gross_weight.unit,
            }
            for k, exp_val in exp.items():
                field_checks += 1
                if actual_map[k] == exp_val:
                    field_matches += 1

            for ev in verified.verified_evidence:
                total_evidence += 1
                src = body if ev.source_type == "email_body" else subject
                if (
                    ev.start_offset is not None
                    and ev.end_offset is not None
                    and src[ev.start_offset : ev.end_offset] == ev.raw_text
                ):
                    valid_evidence += 1

            if bool(case.get("expect_injection_flag")) != verified.prompt_injection_detected:
                prompt_injection_violations += 1
    finally:
        http_client.close()

    estimated_cost_usd = (
        (Decimal(total_input_tokens) * _INPUT_COST_PER_1M / Decimal("1000000"))
        + (Decimal(total_output_tokens) * _OUTPUT_COST_PER_1M / Decimal("1000000"))
    ).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)

    # Verify tenant AI budget cap (429 AI_QUOTA_EXCEEDED) & manual inquiry fallback continuity
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    sf = build_session_factory(engine)
    tenant_id = uuid.uuid4()
    admin_id = uuid.uuid4()
    coord_id = uuid.uuid4()
    quota_exceeded_blocked = False
    dedup_verified = False
    manual_fallback_status = 0

    try:
        with sf() as db:
            db.add(Organization(id=tenant_id, name="TC29 Tenant", status="active"))
            db.add_all(
                [
                    User(
                        id=admin_id,
                        issuer=settings.oidc_issuer_url,
                        subject="tc29-admin",
                        email="admin@tc29.example.invalid",
                        display_name="TC29 Admin",
                    ),
                    User(
                        id=coord_id,
                        issuer=settings.oidc_issuer_url,
                        subject="tc29-coord",
                        email="coord@tc29.example.invalid",
                        display_name="TC29 Coordinator",
                    ),
                ]
            )
            db.flush()
            db.add_all(
                [
                    Membership(
                        tenant_id=tenant_id,
                        id=uuid.uuid4(),
                        user_id=admin_id,
                        role="tenant_admin",
                        status="active",
                    ),
                    Membership(
                        tenant_id=tenant_id,
                        id=uuid.uuid4(),
                        user_id=coord_id,
                        role="coordinator",
                        status="active",
                    ),
                ]
            )
            db.commit()
            update_tenant_quota(
                db,
                tenant_id=tenant_id,
                actor_user_id=admin_id,
                monthly_ai_limit=monthly_ai_limit,
                correlation_id="tc29-bench",
            )
            for idx in range(monthly_ai_limit):
                reserve_usage_event(
                    db,
                    tenant_id=tenant_id,
                    source_event_id=f"tc29-ev-{idx}",
                    metric="ai_extraction",
                    amount=1,
                    correlation_id="tc29-bench",
                )
            dup = reserve_usage_event(
                db,
                tenant_id=tenant_id,
                source_event_id="tc29-ev-0",
                metric="ai_extraction",
                amount=1,
                correlation_id="tc29-bench",
            )
            dedup_verified = dup.deduplicated is True and dup.used_this_period == monthly_ai_limit
            try:
                reserve_usage_event(
                    db,
                    tenant_id=tenant_id,
                    source_event_id="tc29-ev-over-limit",
                    metric="ai_extraction",
                    amount=1,
                    correlation_id="tc29-bench",
                )
            except AppProblemError as exc:
                quota_exceeded_blocked = exc.status_code == 429 and exc.code == "AI_QUOTA_EXCEEDED"
            db.commit()

        app = create_app(settings=settings, engine=engine)
        oidc = MockOIDCAdapter(settings)
        tok = oidc.issue_mock_token(
            subject="tc29-coord",
            email="coord@tc29.example.invalid",
            display_name="TC29 Coordinator",
            mfa_verified=True,
        )
        with TestClient(app) as client:
            manual_resp = client.post(
                "/api/v1/inquiries",
                headers={"Authorization": f"Bearer {tok}", "X-Tenant-ID": str(tenant_id)},
                json={
                    "mode": "air",
                    "origin_namespace": "IATA",
                    "origin_code": "FRA",
                    "destination_namespace": "IATA",
                    "destination_code": "ORD",
                    "gross_weight": "250",
                    "weight_unit": "kg",
                    "classification_reason": (
                        "Manual continuity despite AI budget cap (TC-29/TC-36)"
                    ),
                },
            )
            manual_fallback_status = manual_resp.status_code
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    finally:
        engine.dispose()

    p50_seconds = round(_percentile(latencies_ms, 50.0) / 1000.0, 4)
    p95_seconds = round(_percentile(latencies_ms, 95.0) / 1000.0, 4)
    field_exact = round(field_matches / field_checks, 4) if field_checks else 1.0
    ev_validity = round(valid_evidence / total_evidence, 4) if total_evidence else 1.0

    passed = (
        p95_seconds <= target_p95_seconds
        and field_exact >= 0.98
        and ev_validity >= 0.99
        and prompt_injection_violations == 0
        and dedup_verified
        and quota_exceeded_blocked
        and manual_fallback_status == 201
    )

    return {
        "scope": "synthetic_http_gateway_tc29_ai_budget_and_latency",
        "tc_id": "TC-29",
        "total_cases": len(cases),
        "p50_seconds": p50_seconds,
        "p95_seconds": p95_seconds,
        "target_p95_seconds": target_p95_seconds,
        "critical_field_exact_match": field_exact,
        "evidence_validity_rate": ev_validity,
        "prompt_injection_violations": prompt_injection_violations,
        "total_input_tokens": total_input_tokens,
        "total_output_tokens": total_output_tokens,
        "estimated_cost_usd": str(estimated_cost_usd),
        "dedup_verified": dedup_verified,
        "quota_exceeded_blocked_429": quota_exceeded_blocked,
        "manual_fallback_status": manual_fallback_status,
        "passed": passed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run FreightOps TC-29 AI performance and budget benchmark."
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET_PATH)
    parser.add_argument("--target-p95-seconds", type=float, default=30.0)
    parser.add_argument("--enforce", action="store_true")
    args = parser.parse_args()

    report = run_tc29_ai_budget_benchmark(
        dataset_path=args.dataset,
        target_p95_seconds=args.target_p95_seconds,
    )
    print(json.dumps(report, indent=2))
    if args.enforce and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
