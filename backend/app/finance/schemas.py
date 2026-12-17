"""Pydantic schemas for P2 Decimal invoice reconciliation variance engine (FR-27, TC-26)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class InvoiceLineInput(BaseModel):
    """Single vendor invoice charge line mapped by charge code."""

    model_config = ConfigDict(extra="forbid")

    charge_code: str = Field(min_length=1, max_length=64)
    description: str = Field(default="", max_length=200)
    amount: str = Field(min_length=1, max_length=32)


class InvoiceReconciliationCreateIn(BaseModel):
    """Compare a vendor invoice against an approved quotation revision."""

    model_config = ConfigDict(extra="forbid")

    quote_id: uuid.UUID
    document_id: uuid.UUID | None = None
    invoice_number: str = Field(min_length=1, max_length=128)
    vendor_name: str = Field(min_length=1, max_length=200)
    invoice_currency: str = Field(min_length=3, max_length=8)
    invoice_total: str = Field(min_length=1, max_length=32)
    tolerance_amount: str = Field(default="0.00", min_length=1, max_length=32)
    invoice_lines: list[InvoiceLineInput] = Field(min_length=1)


class InvoiceLineVarianceOut(BaseModel):
    """Deterministic per-charge variance comparing quote line to invoice line."""

    charge_code: str
    quote_amount: str
    invoice_amount: str
    variance_amount: str
    match_status: Literal[
        "matched",
        "overbilled",
        "underbilled",
        "unmatched_invoice_charge",
        "missing_quote_charge",
    ]


class InvoiceReconciliationAckIn(BaseModel):
    """MFA human acknowledgment of variance findings (never authorizes payment)."""

    model_config = ConfigDict(extra="forbid")

    review_note: str = Field(min_length=3, max_length=500)
    expected_version: int = Field(ge=1)


class InvoiceReconciliationOut(BaseModel):
    """Serialized invoice-vs-quote variance analysis with explicit non-payment guard."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    quote_id: uuid.UUID
    quote_revision_id: uuid.UUID
    document_id: uuid.UUID | None
    exception_id: uuid.UUID | None
    invoice_number: str
    vendor_name: str
    quote_currency: str
    invoice_currency: str
    approved_quote_total: str
    invoice_total: str
    variance_amount: str
    variance_percent: str | None
    tolerance_amount: str
    status: str
    line_mappings: list[InvoiceLineVarianceOut]
    payment_authorized: bool
    payment_action_permitted: bool
    created_by_user_id: uuid.UUID
    reviewed_by_user_id: uuid.UUID | None
    review_note: str | None
    reviewed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    version: int


class InvoiceReconciliationListOut(BaseModel):
    """List response for tenant invoice variance analyses."""

    items: list[InvoiceReconciliationOut]
    total: int
