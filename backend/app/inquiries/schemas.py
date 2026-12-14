"""Strict Pydantic v2 schemas for M3 inquiry classification, extraction, and review APIs."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# Location namespaces a rate row can carry (mirrors app.rates.importer.SUPPORTED_NAMESPACES).
# Rate rows store namespaces and codes in upper case and pricing matches them exactly, so an
# inquiry route is normalized the same way or it could never be priced.
ROUTE_NAMESPACES = frozenset({"IATA", "UNLOCODE", "CARRIER_LOC"})


def _normalize_route_code(value: str | None) -> str | None:
    if value is None:
        return None
    code = value.strip().upper()
    if not code:
        raise ValueError("Location code must not be blank.")
    return code


def _normalize_route_namespace(value: str | None) -> str | None:
    if value is None:
        return None
    namespace = value.strip().upper()
    if namespace not in ROUTE_NAMESPACES:
        allowed = ", ".join(sorted(ROUTE_NAMESPACES))
        raise ValueError(f"Location type must be one of: {allowed}.")
    return namespace


class EmailClassification(StrEnum):
    """Typed message classification categories (FR-06, TC-06)."""

    RFQ = "rfq"
    BOOKING_REQUEST = "booking_request"
    DOCUMENTS_RECEIVED = "documents_received"
    TRACKING_INQUIRY = "tracking_inquiry"
    SCHEDULE_CHANGE = "schedule_change"
    COMPLAINT = "complaint"
    SHIPMENT_UPDATE = "shipment_update"
    INVOICE = "invoice"
    OTHER = "other"
    UNKNOWN = "unknown"


class InquiryStatus(StrEnum):
    """RFQ lifecycle states from workflow orchestration spec."""

    NEEDS_REVIEW = "needs_review"
    CLARIFICATION = "clarification"
    CONFIRMED = "confirmed"
    FAILED = "failed"


class FieldState(StrEnum):
    """Extraction confidence/resolution marker for a single field."""

    EXTRACTED = "extracted"
    MISSING = "missing"
    AMBIGUOUS = "ambiguous"
    CONFIRMED = "confirmed"


class ReviewStatus(StrEnum):
    """Evidence pointer verification status."""

    PROPOSED = "proposed"
    VERIFIED = "verified"
    REJECTED = "rejected"
    HUMAN_EDITED = "human_edited"


class EvidencePointerIn(BaseModel):
    """Source character/page pointer produced by extraction adapter."""

    model_config = ConfigDict(extra="forbid")

    source_type: Literal["email_body", "email_subject", "document_text", "manual_note"] = (
        "email_body"
    )
    source_id: uuid.UUID
    start_offset: int | None = Field(default=None, ge=0)
    end_offset: int | None = Field(default=None, ge=0)
    page_number: int | None = Field(default=None, ge=1)
    quote: str = Field(min_length=1, max_length=500)


class ExtractedFieldProposal(BaseModel):
    """Single typed RFQ field proposal with state and source evidence."""

    model_config = ConfigDict(extra="forbid")

    value: str | int | Decimal | None = None
    unit: str | None = None
    namespace: str | None = None
    state: FieldState = FieldState.MISSING
    evidence: list[EvidencePointerIn] = Field(default_factory=list)


class TypedInquiryFieldsProposal(BaseModel):
    """Fixed schema of supported RFQ fields; no arbitrary extra keys permitted."""

    model_config = ConfigDict(extra="forbid")

    mode: ExtractedFieldProposal = Field(default_factory=ExtractedFieldProposal)
    origin: ExtractedFieldProposal = Field(default_factory=ExtractedFieldProposal)
    destination: ExtractedFieldProposal = Field(default_factory=ExtractedFieldProposal)
    commodity: ExtractedFieldProposal = Field(default_factory=ExtractedFieldProposal)
    package_count: ExtractedFieldProposal = Field(default_factory=ExtractedFieldProposal)
    package_type: ExtractedFieldProposal = Field(default_factory=ExtractedFieldProposal)
    gross_weight: ExtractedFieldProposal = Field(default_factory=ExtractedFieldProposal)
    volume: ExtractedFieldProposal = Field(default_factory=ExtractedFieldProposal)
    dimensions_text: ExtractedFieldProposal = Field(default_factory=ExtractedFieldProposal)
    incoterm: ExtractedFieldProposal = Field(default_factory=ExtractedFieldProposal)
    readiness_date: ExtractedFieldProposal = Field(default_factory=ExtractedFieldProposal)


class TypedInquiryProposal(BaseModel):
    """Strict Inquiry agent output schema (`schema_version=1.0`, zero extra keys)."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    classification: EmailClassification
    classification_reason: str = Field(min_length=1, max_length=500)
    fields: TypedInquiryFieldsProposal
    warnings: list[str] = Field(default_factory=list)
    review_required: bool = True


class ManualInquiryCreateIn(BaseModel):
    """Manual fallback inquiry creation payload when AI is disabled or kill-switched."""

    model_config = ConfigDict(extra="forbid")

    email_id: uuid.UUID | None = None
    classification: EmailClassification = EmailClassification.RFQ
    classification_reason: str = Field(default="Manually entered RFQ", min_length=1, max_length=500)
    mode: str | None = Field(default=None, max_length=32)
    origin_code: str | None = Field(default=None, max_length=32)
    origin_namespace: str | None = Field(default=None, max_length=32)
    destination_code: str | None = Field(default=None, max_length=32)
    destination_namespace: str | None = Field(default=None, max_length=32)
    commodity: str | None = Field(default=None, max_length=200)
    package_count: int | None = Field(default=None, ge=1)
    package_type: str | None = Field(default=None, max_length=64)
    gross_weight: Decimal | None = Field(default=None, gt=0)
    weight_unit: str | None = Field(default=None, max_length=16)
    volume: Decimal | None = Field(default=None, gt=0)
    volume_unit: str | None = Field(default=None, max_length=16)
    dimensions_text: str | None = Field(default=None, max_length=200)
    incoterm: str | None = Field(default=None, max_length=16)
    readiness_date: date | None = None

    _route_codes = field_validator("origin_code", "destination_code")(_normalize_route_code)
    _route_namespaces = field_validator("origin_namespace", "destination_namespace")(
        _normalize_route_namespace
    )


class InquiryCorrectionIn(BaseModel):
    """Operator correction creating a new immutable inquiry revision (FR-08, TC-08)."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int | None = Field(default=None, ge=1)
    correction_reason: str = Field(min_length=3, max_length=500)
    classification: EmailClassification | None = None
    classification_reason: str | None = Field(default=None, min_length=1, max_length=500)
    mode: str | None = Field(default=None, max_length=32)
    origin_code: str | None = Field(default=None, max_length=32)
    origin_namespace: str | None = Field(default=None, max_length=32)
    destination_code: str | None = Field(default=None, max_length=32)
    destination_namespace: str | None = Field(default=None, max_length=32)
    commodity: str | None = Field(default=None, max_length=200)
    package_count: int | None = Field(default=None, ge=1)
    package_type: str | None = Field(default=None, max_length=64)
    gross_weight: Decimal | None = Field(default=None, gt=0)
    weight_unit: str | None = Field(default=None, max_length=16)
    volume: Decimal | None = Field(default=None, gt=0)
    volume_unit: str | None = Field(default=None, max_length=16)
    dimensions_text: str | None = Field(default=None, max_length=200)
    incoterm: str | None = Field(default=None, max_length=16)
    readiness_date: date | None = None

    _route_codes = field_validator("origin_code", "destination_code")(_normalize_route_code)
    _route_namespaces = field_validator("origin_namespace", "destination_namespace")(
        _normalize_route_namespace
    )


class InquiryConfirmIn(BaseModel):
    """Explicit confirmation binding exact revision & optimistic concurrency version."""

    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=1)
    expected_version: int = Field(ge=1)


class FieldEvidenceOut(BaseModel):
    """Serialized evidence span shown alongside extracted inquiry fields."""

    id: uuid.UUID
    source_type: str
    source_id: uuid.UUID
    field_path: str
    start_offset: int | None
    end_offset: int | None
    page_number: int | None
    raw_text: str
    normalized_value: str | None
    review_status: str
    created_at: datetime


class InquiryRevisionOut(BaseModel):
    """Immutable revision snapshot returned in inquiry detail views."""

    id: uuid.UUID
    revision: int
    source_kind: str
    mode: str | None
    origin_code: str | None
    origin_namespace: str | None
    destination_code: str | None
    destination_namespace: str | None
    commodity: str | None
    package_count: int | None
    package_type: str | None
    gross_weight: str | None
    weight_unit: str | None
    volume: str | None
    volume_unit: str | None
    dimensions_text: str | None
    incoterm: str | None
    readiness_date: date | None
    correction_reason: str | None
    source_metadata: dict[str, Any]
    created_by_user_id: uuid.UUID | None
    confirmed_by_user_id: uuid.UUID | None
    confirmed_at: datetime | None
    created_at: datetime
    evidence: list[FieldEvidenceOut]


class InquirySummaryOut(BaseModel):
    """Cursor-paginated inquiry list item."""

    id: uuid.UUID
    email_id: uuid.UUID | None
    status: str
    current_revision: int
    classification: str
    classification_reason: str
    review_required: bool
    warnings: list[str]
    version: int
    created_at: datetime
    updated_at: datetime


class InquiryDetailOut(BaseModel):
    """Full inquiry detail with source email text, revisions, and verified evidence."""

    id: uuid.UUID
    email_id: uuid.UUID | None
    source_subject: str | None
    source_sender: str | None
    source_text: str | None
    status: str
    current_revision: int
    classification: str
    classification_reason: str
    review_required: bool
    warnings: list[str]
    missing_fields: list[str]
    version: int
    created_at: datetime
    updated_at: datetime
    revisions: list[InquiryRevisionOut]
