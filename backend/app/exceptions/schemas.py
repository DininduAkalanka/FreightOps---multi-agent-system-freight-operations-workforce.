"""Pydantic v2 schemas for operational exceptions and transition history."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

# Kinds only the system opens, from evidence it recorded itself (document comparison, document
# match review, invoice reconciliation). A person cannot open one through the API: its evidence
# would be typed in, yet the review screen and a mismatch decision treat it as document values.
SYSTEM_EXCEPTION_KINDS = frozenset(
    {"document_match_review", "document_mismatch", "invoice_currency_mismatch", "invoice_variance"}
)

# Evidence a person supplies is a few short fields (ids, a note). These bounds sit far above
# that and stop oversized or deeply nested JSON from being stored and replayed in history.
MAX_EVIDENCE_BYTES = 16_384
MAX_EVIDENCE_DEPTH = 6


def _nests_deeper_than(value: Any, limit: int) -> bool:
    # Iterative, and stops at the first container past the limit.
    stack: list[tuple[Any, int]] = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        if isinstance(item, dict):
            children = list(item.values())
        elif isinstance(item, list):
            children = item
        else:
            continue
        if depth + 1 > limit:
            return True
        stack.extend((child, depth + 1) for child in children)
    return False


def _bounded_evidence(value: dict[str, Any]) -> dict[str, Any]:
    if _nests_deeper_than(value, MAX_EVIDENCE_DEPTH):
        raise ValueError(f"Evidence may nest at most {MAX_EVIDENCE_DEPTH} levels.")
    size = len(json.dumps(value, ensure_ascii=False, default=str).encode("utf-8"))
    if size > MAX_EVIDENCE_BYTES:
        raise ValueError(f"Evidence may be at most {MAX_EVIDENCE_BYTES} bytes as JSON.")
    return value


Evidence = Annotated[dict[str, Any], AfterValidator(_bounded_evidence)]


class ExceptionCreateIn(BaseModel):
    """Create a manual or automated operational exception record."""

    model_config = ConfigDict(extra="forbid")

    linked_type: Literal["shipment", "document", "inquiry", "quote"]
    linked_id: uuid.UUID
    kind: str = Field(min_length=2, max_length=64)
    severity: Literal["low", "medium", "high"] = "medium"
    summary: str = Field(min_length=3, max_length=500)
    evidence_json: Evidence = Field(default_factory=dict)

    @field_validator("kind")
    @classmethod
    def _not_a_system_kind(cls, value: str) -> str:
        if value.strip().lower() in SYSTEM_EXCEPTION_KINDS:
            raise ValueError("This kind is opened only by the system from recorded evidence.")
        return value


class ExceptionAssignIn(BaseModel):
    """Assign exception to active tenant user with optimistic concurrency."""

    model_config = ConfigDict(extra="forbid")

    assigned_to_user_id: uuid.UUID
    expected_version: int = Field(ge=1)


class ExceptionAssigneeOut(BaseModel):
    """Active member who can handle exceptions."""

    user_id: uuid.UUID
    display_name: str
    role: str


class ExceptionResolveIn(BaseModel):
    """Resolve an open/reopened exception with rationale and evidence."""

    model_config = ConfigDict(extra="forbid")

    resolution_reason: str = Field(min_length=3, max_length=500)
    resolution_evidence: Evidence = Field(default_factory=dict)
    expected_version: int = Field(ge=1)


class ExceptionReopenIn(BaseModel):
    """Reopen a resolved exception on new evidence without erasing prior history."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)
    new_evidence: Evidence = Field(default_factory=dict)
    expected_version: int = Field(ge=1)


class ExceptionOut(BaseModel):
    """Serialized exception record with append-only history."""

    id: uuid.UUID
    linked_type: str
    linked_id: uuid.UUID
    kind: str
    severity: str
    state: str
    assigned_to_user_id: uuid.UUID | None
    summary: str
    evidence_json: dict[str, Any]
    history_json: list[dict[str, Any]]
    resolution_reason: str | None
    resolved_by_user_id: uuid.UUID | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    version: int
