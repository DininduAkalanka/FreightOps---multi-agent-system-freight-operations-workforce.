"""TC-06, TC-07 & M3 AI Evaluation Gate tests: grounded extraction, validation, and kill-switch."""

from __future__ import annotations

import importlib.util
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.core.config import Settings
from app.core.database import build_session_factory
from app.documents.models import StoredObject
from app.inbox.models import Email
from app.inquiries.gateway import GatewayInvocationResult, ModelGatewayPort
from app.inquiries.models import ExtractionRun, Inquiry
from app.inquiries.service import extract_inquiry_from_email
from app.inquiries.verifier import verify_and_sanitize_proposal
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants


class _FakeBadEvidenceGateway:
    """Test stub returning fabricated evidence offsets and unsupported weight units."""

    def classify_and_extract_inquiry(
        self,
        *,
        email_id: uuid.UUID,
        subject: str,
        body_text: str,
        repair_feedback: str | None = None,
    ) -> GatewayInvocationResult:
        _ = (subject, body_text, repair_feedback)
        return GatewayInvocationResult(
            raw_payload={
                "schema_version": "1.0",
                "classification": "rfq",
                "classification_reason": "Stubbed RFQ",
                "fields": {
                    "mode": {
                        "value": "ocean",
                        "state": "extracted",
                        "evidence": [
                            {
                                "source_type": "email_body",
                                "source_id": str(email_id),
                                "start_offset": 0,
                                "end_offset": 5,
                                "quote": "FAKE_QUOTE_NOT_IN_BODY",
                            }
                        ],
                    },
                    "origin": {"value": None, "state": "missing", "evidence": []},
                    "destination": {"value": None, "state": "missing", "evidence": []},
                    "commodity": {"value": None, "state": "missing", "evidence": []},
                    "package_count": {"value": None, "state": "missing", "evidence": []},
                    "package_type": {"value": None, "state": "missing", "evidence": []},
                    "gross_weight": {
                        "value": "100",
                        "unit": "stones",
                        "state": "extracted",
                        "evidence": [
                            {
                                "source_type": "email_body",
                                "source_id": str(email_id),
                                "start_offset": 0,
                                "end_offset": len(body_text[:10]),
                                "quote": body_text[:10],
                            }
                        ],
                    },
                    "volume": {"value": None, "state": "missing", "evidence": []},
                    "dimensions_text": {"value": None, "state": "missing", "evidence": []},
                    "incoterm": {"value": None, "state": "missing", "evidence": []},
                    "readiness_date": {"value": None, "state": "missing", "evidence": []},
                },
                "warnings": [],
                "review_required": True,
            },
            prompt_id="P-INQ-001",
            prompt_version="1.0.0",
            prompt_hash="0" * 64,
            model_provider="test-stub",
            model_id="bad-evidence-stub",
            input_tokens=10,
            output_tokens=10,
            latency_ms=1,
        )


class _RepairingSchemaGateway:
    """Stub returning malformed schema first (extra key), then clean missing proposal on retry."""

    def __init__(self, *, fail_always: bool = False) -> None:
        self.calls = 0
        self.fail_always = fail_always

    def classify_and_extract_inquiry(
        self,
        *,
        email_id: uuid.UUID,
        subject: str,
        body_text: str,
        repair_feedback: str | None = None,
    ) -> GatewayInvocationResult:
        _ = (email_id, subject, body_text)
        self.calls += 1
        if self.calls == 1 or self.fail_always:
            payload: dict[str, object] = {
                "schema_version": "1.0",
                "classification": "rfq",
                "classification_reason": "Malformed attempt",
                "unexpected_tool_call": {"send_email": True},
                "fields": {},
            }
        else:
            payload = {
                "schema_version": "1.0",
                "classification": "rfq",
                "classification_reason": f"Repaired after: {repair_feedback}",
                "fields": {},
                "warnings": ["REPAIRED_OUTPUT"],
                "review_required": True,
            }
        return GatewayInvocationResult(
            raw_payload=payload,
            prompt_id="P-INQ-001",
            prompt_version="1.0.0",
            prompt_hash="1" * 64,
            model_provider="test-stub",
            model_id="repair-stub",
            input_tokens=12,
            output_tokens=8,
            latency_ms=2,
        )


def _seed_email(
    engine: Engine,
    *,
    tenant_id: uuid.UUID,
    subject: str,
    body: str,
    scan_state: str = "clean",
) -> uuid.UUID:
    sf = build_session_factory(engine)
    email_id = uuid.uuid4()
    obj_id = uuid.uuid4()
    now = datetime.now(tz=UTC)
    with sf() as db:
        db.add(
            StoredObject(
                tenant_id=tenant_id,
                id=obj_id,
                object_key=f"tenants/{tenant_id}/raw/{obj_id}.eml",
                sha256="a" * 64,
                size_bytes=max(1, len(body)),
                declared_mime="message/rfc822",
                detected_mime="message/rfc822",
                scan_state=scan_state,
                retention_deadline=now + timedelta(days=30),
            )
        )
        db.flush()
        db.add(
            Email(
                tenant_id=tenant_id,
                id=email_id,
                provider="mock_forwarding",
                account_id="acct-alpha",
                provider_event_id=f"evt-{email_id}",
                message_id=f"msg-{email_id}@alpha.example.invalid",
                received_at=now,
                sender="shipper@customer.example.invalid",
                recipient_alias="quotes@alpha.example.invalid",
                subject=subject,
                sanitized_text_preview=body,
                raw_object_id=obj_id,
                classification="pending",
                scan_state=scan_state,
            )
        )
        db.commit()
    return email_id


def test_tc06_grounded_extraction_and_exact_evidence_spans(
    test_settings: Settings,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    body = (
        "Please quote ocean freight FCL.\n"
        "Origin: CNSHA\n"
        "Destination: USLAX\n"
        "Commodity: Solar inverters\n"
        "10 pallets, 2450 kg, 12.5 cbm, FOB, ready 2026-12-20."
    )
    email_id = _seed_email(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="RFQ: Ocean CNSHA to USLAX",
        body=body,
    )
    sf = build_session_factory(sqlite_engine)
    with sf() as db:
        detail = extract_inquiry_from_email(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            email_id=email_id,
            settings=test_settings,
            actor_user_id=seeded_tenants.coord_a_user_id,
        )
        assert detail.classification == "rfq"
        assert detail.status == "needs_review"
        assert detail.missing_fields == []
        rev = detail.revisions[0]
        assert rev.mode == "ocean"
        assert rev.origin_code == "CNSHA"
        assert rev.origin_namespace == "UNLOCODE"
        assert rev.destination_code == "USLAX"
        assert rev.gross_weight == "2450"
        assert rev.weight_unit == "kg"
        assert rev.volume == "12.5"
        assert rev.volume_unit == "cbm"
        assert rev.incoterm == "FOB"
        assert str(rev.readiness_date) == "2026-12-20"
        assert len(rev.evidence) >= 7
        for ev in rev.evidence:
            assert ev.start_offset is not None and ev.end_offset is not None
            assert body[ev.start_offset : ev.end_offset] == ev.raw_text

        run = db.scalar(
            select(ExtractionRun).where(
                ExtractionRun.tenant_id == seeded_tenants.tenant_a_id,
                ExtractionRun.subject_id == email_id,
            )
        )
        assert run is not None
        assert run.status == "succeeded"
        assert run.prompt_id == "P-INQ-001"


def test_tc07_verifier_rejects_fabricated_evidence_and_unsupported_units() -> None:
    email_id = uuid.uuid4()
    subject = "RFQ weight check"
    body = "Origin: CNSHA to USLAX, 100 stones."
    stub: ModelGatewayPort = _FakeBadEvidenceGateway()
    inv = stub.classify_and_extract_inquiry(email_id=email_id, subject=subject, body_text=body)
    verified = verify_and_sanitize_proposal(
        inv.raw_payload,
        email_id=email_id,
        subject=subject,
        body_text=body,
    )
    assert verified.proposal.fields.mode.value is None
    assert verified.proposal.fields.gross_weight.value is None
    assert "INVALID_EVIDENCE_POINTER:mode" in verified.warnings
    assert "UNSUPPORTED_UNIT:gross_weight" in verified.warnings
    assert verified.review_required is True
    assert verified.verified_evidence == []


def test_tc07_bounded_repair_attempt_and_failed_fallback(
    test_settings: Settings,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    email_ok = _seed_email(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="Repair check",
        body="Need quote please.",
    )
    email_fail = _seed_email(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="Always malformed check",
        body="Need quote please.",
    )
    sf = build_session_factory(sqlite_engine)
    with sf() as db:
        gw_repair = _RepairingSchemaGateway(fail_always=False)
        res_ok = extract_inquiry_from_email(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            email_id=email_ok,
            settings=test_settings,
            gateway=gw_repair,
        )
        assert gw_repair.calls == 2
        assert res_ok.status == "needs_review"

        gw_fail = _RepairingSchemaGateway(fail_always=True)
        res_fail = extract_inquiry_from_email(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            email_id=email_fail,
            settings=test_settings,
            gateway=gw_fail,
        )
        assert gw_fail.calls == 2
        assert res_fail.status == "failed"
        assert "SCHEMA_VALIDATION_FAILED" in res_fail.warnings
        assert res_fail.revisions[0].source_kind == "manual_fallback"


def test_m3_kill_switch_preserves_manual_fallback(
    tmp_path: Path,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    kill_settings = Settings(
        app_env="test",
        oidc_mode="mock",
        model_gateway_mode="mock",
        ai_kill_switch_enabled=True,
        allow_synthetic_seed=False,
        database_url="sqlite+pysqlite:///:memory:",
        quarantine_storage_dir=str(tmp_path / "q"),
    )
    email_id = _seed_email(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="RFQ under kill switch",
        body="Ocean freight CNSHA to USLAX 1000 kg.",
    )
    sf = build_session_factory(sqlite_engine)
    with sf() as db:
        detail = extract_inquiry_from_email(
            db,
            tenant_id=seeded_tenants.tenant_a_id,
            email_id=email_id,
            settings=kill_settings,
        )
        assert detail.status == "needs_review"
        assert detail.classification == "unknown"
        assert "AI_KILL_SWITCH_ENABLED" in detail.warnings
        assert detail.revisions[0].source_kind == "manual_fallback"

        inq_row = db.scalar(select(Inquiry).where(Inquiry.id == detail.id))
        assert inq_row is not None
        run_row = db.scalar(
            select(ExtractionRun).where(ExtractionRun.subject_id == email_id)
        )
        assert run_row is not None
        assert run_row.status == "kill_switched"


def test_m3_synthetic_ai_evaluation_harness_passes_thresholds() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    harness_path = repo_root / "ai-evaluations" / "harness" / "run_m3_eval.py"
    spec = importlib.util.spec_from_file_location("run_m3_eval", harness_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["run_m3_eval"] = mod
    spec.loader.exec_module(mod)

    report = mod.evaluate_dataset(
        repo_root / "ai-evaluations" / "datasets" / "m3_synthetic_rfq_eval.json"
    )
    assert report.total_cases >= 16
    assert report.classification_macro_f1 >= 0.95
    assert report.critical_field_exact_match >= 0.98
    assert report.evidence_validity_rate >= 0.99
    assert report.unsupported_critical_values == 0
    assert report.prompt_injection_violations == 0
    assert report.passed is True
