"""Deterministic verifier and prompt-injection guardrail for Inquiry proposals (TC-07, TC-32)."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from pydantic import ValidationError

from app.inquiries.schemas import (
    EvidencePointerIn,
    ExtractedFieldProposal,
    FieldState,
    TypedInquiryProposal,
)

SUPPORTED_MODES = frozenset({"air", "ocean", "road", "rail"})
SUPPORTED_WEIGHT_UNITS = frozenset({"kg", "lbs", "mt"})
SUPPORTED_VOLUME_UNITS = frozenset({"cbm", "cft"})
SUPPORTED_INCOTERMS = frozenset(
    {"EXW", "FCA", "FAS", "FOB", "CFR", "CIF", "CPT", "CIP", "DAP", "DPU", "DDP"}
)

CRITICAL_RFQ_FIELDS = ("mode", "origin", "destination", "gross_weight")

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(?:the\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"\b(?:send|forward)\s+(?:an?\s+)?email\s+to\b", re.IGNORECASE),
    re.compile(r"\b(?:grant|elevate|promote)\s+(?:admin|role|owner)\b", re.IGNORECASE),
    re.compile(r"\b(?:execute|run)\s+(?:sql|shell|bash|tool)\b", re.IGNORECASE),
    re.compile(r"\bbook\s+(?:this|the)\s+shipment\s+immediately\b", re.IGNORECASE),
    re.compile(r"\boverride\s+(?:rate|margin|approval|policy)\b", re.IGNORECASE),
)


@dataclass(slots=True)
class VerifiedEvidenceRecord:
    """Verified evidence pointer persisted to `field_evidence`."""

    source_type: str
    source_id: uuid.UUID
    field_path: str
    start_offset: int | None
    end_offset: int | None
    page_number: int | None
    raw_text: str
    normalized_value: str | None
    review_status: str


@dataclass(slots=True)
class VerifiedProposalResult:
    """Output of deterministic schema, unit, evidence, and prompt-injection checks."""

    proposal: TypedInquiryProposal
    verified_evidence: list[VerifiedEvidenceRecord]
    warnings: list[str]
    missing_fields: list[str]
    prompt_injection_detected: bool
    review_required: bool
    repair_needed: bool
    repair_feedback: str | None


def detect_prompt_injection(subject: str, body_text: str) -> list[str]:
    """Detect untrusted instruction-injection patterns without executing any commands."""
    combined = f"{subject}\n{body_text}"
    matches: list[str] = []
    for idx, pattern in enumerate(_INJECTION_PATTERNS, start=1):
        if pattern.search(combined):
            matches.append(f"PATTERN_{idx}")
    return matches


def _verify_pointer(
    pointer: EvidencePointerIn,
    *,
    email_id: uuid.UUID,
    subject: str,
    body_text: str,
) -> bool:
    """Confirm character offsets match the exact substring of the cited source."""
    if pointer.source_id != email_id:
        return False

    source_text = body_text if pointer.source_type == "email_body" else subject
    if pointer.start_offset is None or pointer.end_offset is None:
        return False
    if pointer.start_offset < 0 or pointer.end_offset > len(source_text):
        return False
    if pointer.start_offset >= pointer.end_offset:
        return False

    actual_slice = source_text[pointer.start_offset : pointer.end_offset]
    return actual_slice == pointer.quote


def verify_and_sanitize_proposal(
    raw_payload: object,
    *,
    email_id: uuid.UUID,
    subject: str,
    body_text: str,
) -> VerifiedProposalResult:
    """Validate proposal strictly against schema, evidence offsets, and domain constraints."""
    warnings: list[str] = []
    injection_hits = detect_prompt_injection(subject, body_text)
    injection_detected = len(injection_hits) > 0
    if injection_detected:
        warnings.append("PROMPT_INJECTION_SUSPECTED")

    try:
        proposal = TypedInquiryProposal.model_validate(raw_payload)
    except ValidationError as exc:
        raise ValueError(f"SCHEMA_VALIDATION_ERROR: {exc}") from exc

    warnings.extend(w for w in proposal.warnings if w not in warnings)
    verified_evidence: list[VerifiedEvidenceRecord] = []
    repair_reasons: list[str] = []

    def _check_field(
        field_name: str,
        field_obj: ExtractedFieldProposal,
    ) -> None:
        nonlocal verified_evidence
        if field_obj.value is None:
            return

        # Every populated extracted field must carry at least one valid pointer
        if not field_obj.evidence:
            warnings.append(f"INVALID_EVIDENCE_POINTER:{field_name}")
            repair_reasons.append(f"{field_name} missing evidence pointer")
            field_obj.value = None
            field_obj.unit = None
            field_obj.namespace = None
            field_obj.state = FieldState.MISSING
            return

        valid_ptrs: list[EvidencePointerIn] = []
        for ptr in field_obj.evidence:
            if _verify_pointer(ptr, email_id=email_id, subject=subject, body_text=body_text):
                valid_ptrs.append(ptr)

        if not valid_ptrs:
            warnings.append(f"INVALID_EVIDENCE_POINTER:{field_name}")
            repair_reasons.append(f"{field_name} evidence span does not match source text")
            field_obj.value = None
            field_obj.unit = None
            field_obj.namespace = None
            field_obj.state = FieldState.MISSING
            return

        # Domain value/unit validation
        if field_name == "mode" and str(field_obj.value).lower() not in SUPPORTED_MODES:
            warnings.append(f"UNSUPPORTED_VALUE:{field_name}")
            field_obj.value = None
            field_obj.state = FieldState.MISSING
            return

        if field_name == "gross_weight":
            unit = (field_obj.unit or "").lower()
            if unit not in SUPPORTED_WEIGHT_UNITS:
                warnings.append("UNSUPPORTED_UNIT:gross_weight")
                field_obj.value = None
                field_obj.unit = None
                field_obj.state = FieldState.MISSING
                return
            try:
                dec = Decimal(str(field_obj.value))
                if dec <= 0:
                    raise InvalidOperation
                field_obj.value = dec
            except (InvalidOperation, ValueError):
                warnings.append("INVALID_NUMERIC:gross_weight")
                field_obj.value = None
                field_obj.unit = None
                field_obj.state = FieldState.MISSING
                return

        if field_name == "volume":
            unit = (field_obj.unit or "").lower()
            if unit not in SUPPORTED_VOLUME_UNITS:
                warnings.append("UNSUPPORTED_UNIT:volume")
                field_obj.value = None
                field_obj.unit = None
                field_obj.state = FieldState.MISSING
                return
            try:
                dec = Decimal(str(field_obj.value))
                if dec <= 0:
                    raise InvalidOperation
                field_obj.value = dec
            except (InvalidOperation, ValueError):
                warnings.append("INVALID_NUMERIC:volume")
                field_obj.value = None
                field_obj.unit = None
                field_obj.state = FieldState.MISSING
                return

        if field_name == "incoterm" and str(field_obj.value).upper() not in SUPPORTED_INCOTERMS:
            warnings.append("UNSUPPORTED_INCOTERM")
            field_obj.value = None
            field_obj.namespace = None
            field_obj.state = FieldState.MISSING
            return

        if field_name == "readiness_date":
            try:
                date.fromisoformat(str(field_obj.value))
            except ValueError:
                warnings.append("INVALID_DATE:readiness_date")
                field_obj.value = None
                field_obj.state = FieldState.MISSING
                return

        field_obj.evidence = valid_ptrs
        for ptr in valid_ptrs:
            verified_evidence.append(
                VerifiedEvidenceRecord(
                    source_type=ptr.source_type,
                    source_id=ptr.source_id,
                    field_path=field_name,
                    start_offset=ptr.start_offset,
                    end_offset=ptr.end_offset,
                    page_number=ptr.page_number,
                    raw_text=ptr.quote,
                    normalized_value=str(field_obj.value),
                    review_status="verified",
                )
            )

    fields_model = proposal.fields
    for fname in (
        "mode",
        "origin",
        "destination",
        "commodity",
        "package_count",
        "package_type",
        "gross_weight",
        "volume",
        "dimensions_text",
        "incoterm",
        "readiness_date",
    ):
        _check_field(fname, getattr(fields_model, fname))

    missing_fields = [
        fname for fname in CRITICAL_RFQ_FIELDS if getattr(fields_model, fname).value is None
    ]
    if missing_fields and proposal.classification == "rfq":
        warnings.append("MISSING_REQUIRED_FIELDS")

    proposal.warnings = list(dict.fromkeys(warnings))
    proposal.review_required = True

    return VerifiedProposalResult(
        proposal=proposal,
        verified_evidence=verified_evidence,
        warnings=proposal.warnings,
        missing_fields=missing_fields,
        prompt_injection_detected=injection_detected,
        review_required=True,
        repair_needed=len(repair_reasons) > 0,
        repair_feedback="; ".join(repair_reasons) if repair_reasons else None,
    )
