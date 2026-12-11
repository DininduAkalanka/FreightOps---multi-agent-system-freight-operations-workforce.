"""M6 document structured extraction, deterministic shipment matching, and comparison (TC-09/10)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.dependencies import TenantContext
from app.core.errors import AppProblemError
from app.documents.models import Document, DocumentExtraction, StoredObject
from app.exceptions.models import ExceptionRecord
from app.exceptions.router import _serialize_exception, open_exception_record
from app.exceptions.schemas import ExceptionOut
from app.shipments.models import Shipment

_WEIGHT_KG: dict[str, Decimal] = {
    "kg": Decimal("1"),
    "mt": Decimal("1000"),
    "lbs": Decimal("0.45359237"),
}


class DocumentExtractIn(BaseModel):
    """Trigger extraction over clean quarantined document text content."""

    model_config = ConfigDict(extra="forbid")

    doc_type: Literal[
        "commercial_invoice",
        "packing_list",
        "bill_of_lading",
        "air_waybill",
        "pod",
        "other",
    ] | None = None
    text_content: str = Field(min_length=5, max_length=200_000)


class DocumentLinkShipmentIn(BaseModel):
    """Explicit operator link confirming document -> shipment attachment."""

    model_config = ConfigDict(extra="forbid")

    shipment_id: uuid.UUID


class DocumentCompareIn(BaseModel):
    """Compare extracted fields semantically across tenant documents (FR-10, TC-10)."""

    model_config = ConfigDict(extra="forbid")

    document_ids: list[uuid.UUID] = Field(min_length=2, max_length=10)
    shipment_id: uuid.UUID | None = None

    @field_validator("document_ids")
    @classmethod
    def _documents_are_distinct(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(value)) != len(value):
            raise ValueError("Each document may be listed only once.")
        return value


class DocumentExtractionOut(BaseModel):
    """Serialized extracted document metadata + matching outcome."""

    id: uuid.UUID
    document_id: uuid.UUID
    shipment_id: uuid.UUID | None
    doc_type: str
    external_ref: str | None
    origin_code: str | None
    destination_code: str | None
    gross_weight: str | None
    net_weight: str | None
    weight_unit: str | None
    package_count: int | None
    currency: str | None
    total_amount: str | None
    match_status: str
    evidence_json: list[dict[str, Any]]
    exceptions_opened: list[ExceptionOut]
    created_at: datetime


class DocumentMismatchOut(BaseModel):
    """Detected cross-document semantic discrepancy."""

    field_name: str
    values_by_document: dict[str, str]
    detail: str


class DocumentCompareOut(BaseModel):
    """Cross-document semantic comparison outcome."""

    matched_fields: list[str]
    mismatches: list[DocumentMismatchOut]
    exceptions_opened: list[ExceptionOut]
    exceptions_already_recorded: list[ExceptionOut]


def _fmt_dec(val: Decimal | None) -> str | None:
    if val is None:
        return None
    norm = val.normalize()
    _, _, exp = norm.as_tuple()
    if isinstance(exp, int) and exp > 0:
        norm = norm.quantize(Decimal(1))
    return format(norm, "f")


def _detect_doc_type(text: str, explicit: str | None) -> str:
    if explicit:
        return explicit
    low = text.lower()
    if "packing list" in low:
        return "packing_list"
    if "commercial invoice" in low or "invoice #" in low:
        return "commercial_invoice"
    if "air waybill" in low or "awb" in low:
        return "air_waybill"
    if "bill of lading" in low or "b/l" in low:
        return "bill_of_lading"
    if "proof of delivery" in low or "pod" in low:
        return "pod"
    return "other"


# Document text is untrusted and can be long, so every repetition is bounded: adjacent unbounded
# ones make matching time grow with the square of the text length. Number lengths also keep every
# value within its database column.
_GAP = r"\s{0,50}"
_SEPARATOR = _GAP + r"[:\-]?" + _GAP
_WEIGHT = r"(\d{1,9}(?:\.\d{1,6})?)" + _GAP + r"(kg|lbs|mt)\b"
_WEIGHT_WORD = r"(?:" + _GAP + r"weight)?"
_CODE = r"([A-Z]{3,5})\b"

_REFERENCE_RX = re.compile(
    r"\b(?:ref(?:erence)?|awb|b/l)\b" + _GAP + r"[:#\-]?" + _GAP + r"([A-Z0-9\-]{3,40})",
    re.IGNORECASE,
)
_ORIGIN_RX = re.compile(r"\b(?:origin|pol)" + _SEPARATOR + _CODE, re.IGNORECASE)
_DESTINATION_RX = re.compile(r"\b(?:destination|pod)" + _SEPARATOR + _CODE, re.IGNORECASE)
_GROSS_RX = re.compile(r"\bgross" + _WEIGHT_WORD + _SEPARATOR + _WEIGHT, re.IGNORECASE)
_NET_RX = re.compile(r"\bnet" + _WEIGHT_WORD + _SEPARATOR + _WEIGHT, re.IGNORECASE)
_PACKAGES_RX = re.compile(
    r"(?<![\w.,])(\d{1,9})" + _GAP + r"(?:packages?|pallets?|cartons?|pkgs?)\b", re.IGNORECASE
)
# The trailing check refuses a number that continues, such as "1,200", instead of reading "1".
_TOTAL_RX = re.compile(
    r"\btotal"
    + _SEPARATOR
    + r"(USD|EUR|GBP|SGD|CNY|JPY)"
    + _GAP
    + r"(\d{1,12}(?:\.\d{1,6})?)(?![.,]?\d)",
    re.IGNORECASE,
)


def _extract_fields_with_evidence(text: str) -> dict[str, Any]:
    evidence: list[dict[str, Any]] = []
    out: dict[str, Any] = {
        "external_ref": None,
        "origin_code": None,
        "destination_code": None,
        "gross_weight": None,
        "net_weight": None,
        "weight_unit": None,
        "package_count": None,
        "currency": None,
        "total_amount": None,
    }

    m_ref = _REFERENCE_RX.search(text)
    if m_ref:
        out["external_ref"] = m_ref.group(1).strip()
        evidence.append(
            {
                "field": "external_ref",
                "page": 1,
                "start": m_ref.start(1),
                "end": m_ref.end(1),
                "quote": m_ref.group(1),
            }
        )

    m_orig = _ORIGIN_RX.search(text)
    if m_orig:
        out["origin_code"] = m_orig.group(1).upper()
        evidence.append(
            {"field": "origin_code", "page": 1, "quote": m_orig.group(0)}
        )

    m_dest = _DESTINATION_RX.search(text)
    if m_dest:
        out["destination_code"] = m_dest.group(1).upper()
        evidence.append(
            {"field": "destination_code", "page": 1, "quote": m_dest.group(0)}
        )

    m_gross = _GROSS_RX.search(text)
    if m_gross:
        out["gross_weight"] = Decimal(m_gross.group(1))
        out["weight_unit"] = m_gross.group(2).lower()
        evidence.append({"field": "gross_weight", "page": 1, "quote": m_gross.group(0)})

    m_net = _NET_RX.search(text)
    if m_net:
        out["net_weight"] = Decimal(m_net.group(1))
        net_unit = m_net.group(2).lower()
        if out["gross_weight"] is None:
            out["weight_unit"] = net_unit
        elif out["weight_unit"] != net_unit:
            # One unit is stored per extraction, so mixed units are normalized to kilograms.
            precision = Decimal("0.0001")
            out["gross_weight"] = (
                out["gross_weight"] * _WEIGHT_KG[out["weight_unit"]]
            ).quantize(precision)
            out["net_weight"] = (out["net_weight"] * _WEIGHT_KG[net_unit]).quantize(precision)
            out["weight_unit"] = "kg"
        evidence.append({"field": "net_weight", "page": 1, "quote": m_net.group(0)})

    m_pkg = _PACKAGES_RX.search(text)
    if m_pkg:
        out["package_count"] = int(m_pkg.group(1))
        evidence.append({"field": "package_count", "page": 1, "quote": m_pkg.group(0)})

    m_tot = _TOTAL_RX.search(text)
    if m_tot:
        out["currency"] = m_tot.group(1).upper()
        out["total_amount"] = Decimal(m_tot.group(2))
        evidence.append({"field": "total_amount", "page": 1, "quote": m_tot.group(0)})

    out["evidence"] = evidence
    return out


def _load_safe_document(
    db: Session, *, tenant_id: uuid.UUID, document_id: uuid.UUID
) -> Document:
    """Load and lock a document that passed its security scan, or refuse.

    The stored object's scan verdict is authoritative; the status also excludes uploads that
    never finished, were blocked, or were deleted by a privacy request. The row lock makes
    concurrent extract, link and compare requests on one document run one after another.
    """
    doc = db.scalar(
        select(Document)
        .where(Document.tenant_id == tenant_id, Document.id == document_id)
        .with_for_update()
    )
    if doc is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="DOCUMENT_NOT_FOUND",
            title="Document not found",
            detail="No document exists in the active tenant with that identifier.",
        )
    scan_state = db.scalar(
        select(StoredObject.scan_state).where(
            StoredObject.tenant_id == tenant_id, StoredObject.id == doc.object_id
        )
    )
    if scan_state != "clean" or doc.parse_status != "ready_for_extraction":
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="DOCUMENT_NOT_SAFE",
            title="Document cannot be used",
            detail=(
                f"Document scan is '{scan_state}' and status is '{doc.parse_status}'; "
                "processing denied."
            ),
        )
    return doc


def _recorded_exception(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    kind: str,
    actor_id: str,
    linked_ids: list[uuid.UUID],
    evidence: dict[str, Any],
) -> ExceptionRecord | None:
    """Find the exception the system already opened for exactly this evidence, open or resolved.

    Only system-opened records count, so a manually created exception cannot suppress a check.
    """
    rows = db.scalars(
        select(ExceptionRecord)
        .where(
            ExceptionRecord.tenant_id == tenant_id,
            ExceptionRecord.kind == kind,
            ExceptionRecord.linked_id.in_(linked_ids),
        )
        .order_by(ExceptionRecord.created_at.desc())
    )
    for row in rows:
        opened_by = row.history_json[0].get("actor_id") if row.history_json else None
        if opened_by == actor_id and row.evidence_json == evidence:
            return row
    return None


def extract_and_match_document(
    db: Session,
    *,
    ctx: TenantContext,
    document_id: uuid.UUID,
    payload: DocumentExtractIn,
    correlation_id: str | None = None,
) -> DocumentExtractionOut:
    """Extract fields from safe scanned document and run deterministic shipment matching."""
    doc = _load_safe_document(db, tenant_id=ctx.tenant_id, document_id=document_id)
    detected_type = _detect_doc_type(payload.text_content, payload.doc_type)
    parsed = _extract_fields_with_evidence(payload.text_content)
    ext_ref = parsed["external_ref"]
    opened_exceptions: list[ExceptionOut] = []
    match_status = "unmatched"

    linked_shipment_id = doc.shipment_id
    if linked_shipment_id is not None:
        match_status = "matched"
    if ext_ref:
        candidates = list(
            db.scalars(
                select(Shipment)
                .where(
                    Shipment.tenant_id == ctx.tenant_id,
                    Shipment.external_ref == ext_ref,
                )
                .order_by(Shipment.id)
            ).all()
        )
        review: tuple[str, str, dict[str, Any]] | None = None
        if linked_shipment_id is not None:
            # An existing link is never changed by extraction, only by an explicit confirmation.
            if candidates and all(c.id != linked_shipment_id for c in candidates):
                review = (
                    "high",
                    f"Reference '{ext_ref}' belongs to a different shipment than the one linked; "
                    "human confirmation required.",
                    {
                        "external_ref": ext_ref,
                        "linked_shipment_id": str(linked_shipment_id),
                        "candidate_ids": [str(c.id) for c in candidates],
                    },
                )
        elif len(candidates) > 1:
            review = (
                "high",
                f"Ambiguous shipment reference '{ext_ref}': "
                f"{len(candidates)} candidate shipments found; manual link required.",
                {"external_ref": ext_ref, "candidate_ids": [str(c.id) for c in candidates]},
            )
        elif len(candidates) == 1:
            cand = candidates[0]
            route_ok = (
                parsed["origin_code"] is not None
                and parsed["destination_code"] is not None
                and parsed["origin_code"] == cand.origin_code
                and parsed["destination_code"] == cand.destination_code
            )
            if route_ok:
                doc.shipment_id = cand.id
                match_status = "matched"
            else:
                review = (
                    "medium",
                    f"Reference '{ext_ref}' matched 1 shipment without full route "
                    "corroboration; human confirmation required.",
                    {
                        "external_ref": ext_ref,
                        "candidate_id": str(cand.id),
                        "extracted_origin": parsed["origin_code"],
                        "extracted_destination": parsed["destination_code"],
                    },
                )
        if review is not None:
            severity, summary, review_evidence = review
            match_status = "review_required"
            recorded = _recorded_exception(
                db,
                tenant_id=ctx.tenant_id,
                kind="document_match_review",
                actor_id="doc-matcher",
                linked_ids=[doc.id],
                evidence=review_evidence,
            )
            if recorded is None:
                exc = open_exception_record(
                    db,
                    tenant_id=ctx.tenant_id,
                    actor_kind="system",
                    actor_id="doc-matcher",
                    linked_type="document",
                    linked_id=doc.id,
                    kind="document_match_review",
                    severity=severity,
                    summary=summary,
                    evidence_json=review_evidence,
                    correlation_id=correlation_id,
                )
                opened_exceptions.append(_serialize_exception(exc))

    doc.doc_type = detected_type
    ext_row = DocumentExtraction(
        tenant_id=ctx.tenant_id,
        document_id=doc.id,
        doc_type=detected_type,
        external_ref=ext_ref,
        origin_code=parsed["origin_code"],
        destination_code=parsed["destination_code"],
        gross_weight=parsed["gross_weight"],
        net_weight=parsed["net_weight"],
        weight_unit=parsed["weight_unit"],
        package_count=parsed["package_count"],
        currency=parsed["currency"],
        total_amount=parsed["total_amount"],
        match_status=match_status,
        evidence_json=parsed["evidence"],
    )
    db.add(ext_row)
    db.flush()

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="document.extracted",
        resource_type="document",
        resource_id=str(doc.id),
        policy_result="allowed",
        delta={"doc_type": detected_type, "match_status": match_status},
        correlation_id=correlation_id,
    )
    db.commit()

    return DocumentExtractionOut(
        id=ext_row.id,
        document_id=doc.id,
        shipment_id=doc.shipment_id,
        doc_type=ext_row.doc_type,
        external_ref=ext_row.external_ref,
        origin_code=ext_row.origin_code,
        destination_code=ext_row.destination_code,
        gross_weight=_fmt_dec(ext_row.gross_weight),
        net_weight=_fmt_dec(ext_row.net_weight),
        weight_unit=ext_row.weight_unit,
        package_count=ext_row.package_count,
        currency=ext_row.currency,
        total_amount=_fmt_dec(ext_row.total_amount),
        match_status=ext_row.match_status,
        evidence_json=list(ext_row.evidence_json or []),
        exceptions_opened=opened_exceptions,
        created_at=ext_row.created_at,
    )


def link_document_to_shipment(
    db: Session,
    *,
    ctx: TenantContext,
    document_id: uuid.UUID,
    shipment_id: uuid.UUID,
    correlation_id: str | None = None,
) -> DocumentExtractionOut:
    """Confirm tenant-scoped document -> shipment linkage explicitly."""
    doc = _load_safe_document(db, tenant_id=ctx.tenant_id, document_id=document_id)
    shipment = db.scalar(
        select(Shipment).where(
            Shipment.tenant_id == ctx.tenant_id, Shipment.id == shipment_id
        )
    )
    if shipment is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="SHIPMENT_NOT_FOUND",
            title="Shipment not found",
            detail="No shipment exists in active tenant with that identifier.",
        )

    previous_shipment_id = doc.shipment_id
    doc.shipment_id = shipment.id
    latest = db.scalar(
        select(DocumentExtraction)
        .where(
            DocumentExtraction.tenant_id == ctx.tenant_id,
            DocumentExtraction.document_id == doc.id,
        )
        .order_by(DocumentExtraction.created_at.desc())
    )
    if latest is not None:
        latest.match_status = "matched"

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="document.linked_to_shipment",
        resource_type="document",
        resource_id=str(doc.id),
        policy_result="allowed",
        delta={
            "shipment_id": str(shipment.id),
            "previous_shipment_id": str(previous_shipment_id) if previous_shipment_id else None,
        },
        correlation_id=correlation_id,
    )
    db.commit()

    if latest is None:
        return DocumentExtractionOut(
            id=doc.id,
            document_id=doc.id,
            shipment_id=doc.shipment_id,
            doc_type=doc.doc_type,
            external_ref=shipment.external_ref,
            origin_code=shipment.origin_code,
            destination_code=shipment.destination_code,
            gross_weight=None,
            net_weight=None,
            weight_unit=None,
            package_count=None,
            currency=None,
            total_amount=None,
            match_status="matched",
            evidence_json=[],
            exceptions_opened=[],
            created_at=doc.created_at,
        )
    return DocumentExtractionOut(
        id=latest.id,
        document_id=doc.id,
        shipment_id=doc.shipment_id,
        doc_type=latest.doc_type,
        external_ref=latest.external_ref,
        origin_code=latest.origin_code,
        destination_code=latest.destination_code,
        gross_weight=_fmt_dec(latest.gross_weight),
        net_weight=_fmt_dec(latest.net_weight),
        weight_unit=latest.weight_unit,
        package_count=latest.package_count,
        currency=latest.currency,
        total_amount=_fmt_dec(latest.total_amount),
        match_status=latest.match_status,
        evidence_json=list(latest.evidence_json or []),
        exceptions_opened=[],
        created_at=latest.created_at,
    )


def compare_extracted_documents(
    db: Session,
    *,
    ctx: TenantContext,
    payload: DocumentCompareIn,
    correlation_id: str | None = None,
) -> DocumentCompareOut:
    """Compare semantically equivalent fields (gross vs gross, never gross vs net) (TC-10)."""
    if payload.shipment_id is not None:
        shipment_exists = db.scalar(
            select(Shipment.id).where(
                Shipment.tenant_id == ctx.tenant_id, Shipment.id == payload.shipment_id
            )
        )
        if shipment_exists is None:
            raise AppProblemError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="SHIPMENT_NOT_FOUND",
                title="Shipment not found",
                detail="No shipment exists in active tenant with that identifier.",
            )
    # Sorted so that overlapping comparisons always lock documents in the same order.
    for doc_id in sorted(payload.document_ids):
        _load_safe_document(db, tenant_id=ctx.tenant_id, document_id=doc_id)

    extractions: list[DocumentExtraction] = []
    for doc_id in payload.document_ids:
        latest = db.scalar(
            select(DocumentExtraction)
            .where(
                DocumentExtraction.tenant_id == ctx.tenant_id,
                DocumentExtraction.document_id == doc_id,
            )
            .order_by(DocumentExtraction.created_at.desc())
        )
        if latest is None:
            raise AppProblemError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="DOCUMENT_EXTRACTION_NOT_FOUND",
                title="Missing document extraction",
                detail=f"Document {doc_id} has not been extracted yet.",
            )
        extractions.append(latest)

    mismatches: list[DocumentMismatchOut] = []
    matched_fields: list[str] = []
    opened: list[ExceptionOut] = []
    already_recorded: list[ExceptionOut] = []

    def _norm_weight_kg(val: Decimal | None, unit: str | None) -> Decimal | None:
        if val is None or not unit or unit.lower() not in _WEIGHT_KG:
            return None
        return (Decimal(str(val)) * _WEIGHT_KG[unit.lower()]).quantize(Decimal("0.01"))

    # 1. Gross weight vs Gross weight only (never net_weight!)
    gross_map: dict[str, tuple[Decimal, str]] = {}
    for ex in extractions:
        kg = _norm_weight_kg(ex.gross_weight, ex.weight_unit)
        if kg is not None:
            gross_map[str(ex.document_id)] = (kg, f"{_fmt_dec(ex.gross_weight)} {ex.weight_unit}")

    if len(gross_map) >= 2:
        distinct_kg = {v[0] for v in gross_map.values()}
        if len(distinct_kg) > 1:
            disp = {k: v[1] for k, v in gross_map.items()}
            mismatches.append(
                DocumentMismatchOut(
                    field_name="gross_weight",
                    values_by_document=disp,
                    detail=f"Gross weight discrepancy across documents: {disp}",
                )
            )
        else:
            matched_fields.append("gross_weight")

    # 2. Net weight vs Net weight only
    net_map: dict[str, tuple[Decimal, str]] = {}
    for ex in extractions:
        kg = _norm_weight_kg(ex.net_weight, ex.weight_unit)
        if kg is not None:
            net_map[str(ex.document_id)] = (kg, f"{_fmt_dec(ex.net_weight)} {ex.weight_unit}")
    if len(net_map) >= 2:
        distinct_net = {v[0] for v in net_map.values()}
        if len(distinct_net) > 1:
            disp = {k: v[1] for k, v in net_map.items()}
            mismatches.append(
                DocumentMismatchOut(
                    field_name="net_weight",
                    values_by_document=disp,
                    detail=f"Net weight discrepancy across documents: {disp}",
                )
            )
        else:
            matched_fields.append("net_weight")

    # 3. Package count, Origin, Destination
    for field_name in ("package_count", "origin_code", "destination_code"):
        vals = {
            str(ex.document_id): str(getattr(ex, field_name))
            for ex in extractions
            if getattr(ex, field_name) is not None
        }
        if len(vals) >= 2:
            if len(set(vals.values())) > 1:
                mismatches.append(
                    DocumentMismatchOut(
                        field_name=field_name,
                        values_by_document=vals,
                        detail=f"{field_name} discrepancy across documents: {vals}",
                    )
                )
            else:
                matched_fields.append(field_name)

    target_linked_type = "shipment" if payload.shipment_id else "document"
    target_linked_id = payload.shipment_id or payload.document_ids[0]
    linked_ids = [*payload.document_ids, *([payload.shipment_id] if payload.shipment_id else [])]
    for mm in mismatches:
        mismatch_evidence = {"field_name": mm.field_name, "values": mm.values_by_document}
        recorded = _recorded_exception(
            db,
            tenant_id=ctx.tenant_id,
            kind="document_mismatch",
            actor_id="doc-comparator",
            linked_ids=linked_ids,
            evidence=mismatch_evidence,
        )
        if recorded is not None:
            already_recorded.append(_serialize_exception(recorded))
            continue
        exc = open_exception_record(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="system",
            actor_id="doc-comparator",
            linked_type=target_linked_type,
            linked_id=target_linked_id,
            kind="document_mismatch",
            severity="high" if mm.field_name in {"gross_weight", "origin_code"} else "medium",
            summary=mm.detail,
            evidence_json=mismatch_evidence,
            correlation_id=correlation_id,
        )
        opened.append(_serialize_exception(exc))

    db.commit()
    return DocumentCompareOut(
        matched_fields=matched_fields,
        mismatches=mismatches,
        exceptions_opened=opened,
        exceptions_already_recorded=already_recorded,
    )
