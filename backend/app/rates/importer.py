"""Deterministic CSV rate table parser, formula-injection guard, and overlap validator."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from itertools import islice

from app.core.errors import FieldErrorDetail

REQUIRED_RATE_COLUMNS = (
    "rate_ref",
    "carrier_ref",
    "mode",
    "origin_namespace",
    "origin_code",
    "destination_namespace",
    "destination_code",
    "service",
    "basis",
    "min_qty",
    "max_qty",
    "currency",
    "unit_amount",
    "minimum_charge",
    "effective_from",
    "effective_to",
)

SUPPORTED_MODES = frozenset({"air", "ocean", "road", "rail"})
SUPPORTED_NAMESPACES = frozenset({"IATA", "UNLOCODE", "CARRIER_LOC"})
SUPPORTED_BASES = frozenset({"per_kg", "per_cbm", "flat", "per_container"})
SUPPORTED_CURRENCIES = frozenset({"USD", "EUR", "GBP", "SGD", "CNY", "JPY"})
CURRENCY_QUANTIZE: dict[str, Decimal] = {
    "USD": Decimal("0.01"),
    "EUR": Decimal("0.01"),
    "GBP": Decimal("0.01"),
    "SGD": Decimal("0.01"),
    "CNY": Decimal("0.01"),
    "JPY": Decimal("1"),
}

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

MAX_RATE_ROWS = 5_000
MAX_REPORTED_ERRORS = 100
_MAX_PRIORITY = 2_147_483_647

# Column sizes, checked here so a bad cell is a reported row error and not a database failure.
_TEXT_LIMITS: dict[str, int] = {
    "rate_ref": 64,
    "carrier_ref": 64,
    "origin_code": 32,
    "destination_code": 32,
    "service": 64,
    "surcharge_rule_ref": 64,
    "volumetric_divisor_ref": 64,
}
_QTY_DIGITS = (12, 4)
_AMOUNT_DIGITS = (14, 6)


@dataclass(frozen=True, slots=True)
class ParsedRateRow:
    """Validated normalized rate row ready for atomic database persistence."""

    rate_ref: str
    carrier_ref: str
    mode: str
    origin_namespace: str
    origin_code: str
    destination_namespace: str
    destination_code: str
    service: str
    basis: str
    min_qty: Decimal
    max_qty: Decimal
    currency: str
    unit_amount: Decimal
    minimum_charge: Decimal
    effective_from: date
    effective_to: date
    priority: int
    surcharge_rule_ref: str | None
    volumetric_divisor_ref: str | None


@dataclass(frozen=True, slots=True)
class RateImportParseResult:
    """Result of CSV validation: either valid normalized rows + hash or row-level errors."""

    rows: list[ParsedRateRow]
    content_hash: str
    errors: list[FieldErrorDetail]


def _has_formula_payload(raw_value: str) -> bool:
    stripped = raw_value.lstrip()
    if not stripped:
        return False
    if stripped[0] in ("=", "@", "\t", "\r"):
        return True
    if stripped[0] in ("+", "-"):
        # Allow pure negative numeric literals like "-5.00" to fail numeric validation cleanly,
        # while blocking formula payloads such as "+1+1" or "-2*A1".
        try:
            Decimal(stripped)
            return any(ch.isalpha() or ch in ("(", ")", "|", "!") for ch in stripped)
        except (InvalidOperation, ValueError):
            return True
    return False


def _parse_decimal(
    raw_value: str,
    *,
    row_num: int,
    field: str,
    allow_zero: bool,
    errors: list[FieldErrorDetail],
) -> Decimal | None:
    cleaned = raw_value.strip()
    if not cleaned or cleaned[0] in ("=", "@"):
        errors.append(
            FieldErrorDetail(field=f"row[{row_num}].{field}", reason="Invalid numeric value")
        )
        return None
    try:
        dec = Decimal(cleaned)
    except (InvalidOperation, ValueError):
        errors.append(
            FieldErrorDetail(field=f"row[{row_num}].{field}", reason="Invalid decimal format")
        )
        return None
    if not dec.is_finite():
        errors.append(
            FieldErrorDetail(field=f"row[{row_num}].{field}", reason="Non-finite decimal")
        )
        return None
    if dec < 0 or (not allow_zero and dec <= 0):
        errors.append(
            FieldErrorDetail(
                field=f"row[{row_num}].{field}",
                reason="Amount must be non-negative" if allow_zero else "Amount must be > 0",
            )
        )
        return None
    whole_digits, decimals = _QTY_DIGITS if field.endswith("_qty") else _AMOUNT_DIGITS
    if dec and (
        dec.adjusted() >= whole_digits or dec != dec.quantize(Decimal(1).scaleb(-decimals))
    ):
        # Storing it would round the value, so the published rate would differ from the file.
        errors.append(
            FieldErrorDetail(
                field=f"row[{row_num}].{field}",
                reason=f"At most {whole_digits} whole digits and {decimals} decimal places",
            )
        )
        return None
    return dec


def _invalid_file(reason: str) -> RateImportParseResult:
    return RateImportParseResult(
        rows=[], content_hash="", errors=[FieldErrorDetail(field="csv_content", reason=reason)]
    )


def _limit_errors(errors: list[FieldErrorDetail]) -> list[FieldErrorDetail]:
    if len(errors) <= MAX_REPORTED_ERRORS:
        return errors
    return [
        *errors[:MAX_REPORTED_ERRORS],
        FieldErrorDetail(field="csv_content", reason="More problems were found but not listed"),
    ]


def parse_and_validate_rate_csv(
    csv_content: str,
    *,
    known_rule_refs: Mapping[str, str],
) -> RateImportParseResult:
    """Validate CSV structure, domain rules, formula injection, and band overlaps."""
    errors: list[FieldErrorDetail] = []
    if "\x00" in csv_content:
        return _invalid_file("The file contains invalid characters")
    try:
        reader = csv.DictReader(io.StringIO(csv_content.strip()))
        fieldnames = reader.fieldnames
        raw_rows = list(islice(reader, MAX_RATE_ROWS + 1)) if fieldnames else []
    except csv.Error:
        return _invalid_file("The file is not a readable CSV")
    if not fieldnames:
        return _invalid_file("Missing CSV header row")
    if len(raw_rows) > MAX_RATE_ROWS:
        return _invalid_file(f"At most {MAX_RATE_ROWS} rows can be imported at once")

    headers = {h.strip() for h in fieldnames if h is not None}
    missing_cols = [c for c in REQUIRED_RATE_COLUMNS if c not in headers]
    if missing_cols:
        return RateImportParseResult(
            rows=[],
            content_hash="",
            errors=[
                FieldErrorDetail(
                    field="csv_content",
                    reason=f"Missing required columns: {', '.join(missing_cols)}",
                )
            ],
        )

    parsed_rows: list[ParsedRateRow] = []
    row_numbers: list[int] = []
    for row_num, raw_row in enumerate(raw_rows, start=2):
        normalized_dict = {
            (k.strip() if k else ""): (v.strip() if isinstance(v, str) else "")
            for k, v in raw_row.items()
        }

        # Reject formula/CSV injection across every cell (TC-11)
        formula_flagged = False
        for col, cell in normalized_dict.items():
            if col and _has_formula_payload(cell):
                errors.append(
                    FieldErrorDetail(
                        field=f"row[{row_num}].{col}",
                        reason="Formula-like prefix blocked by CSV security policy",
                    )
                )
                formula_flagged = True
        if formula_flagged:
            continue

        rate_ref = normalized_dict.get("rate_ref", "")
        carrier_ref = normalized_dict.get("carrier_ref", "")
        too_long = [
            column
            for column, limit in _TEXT_LIMITS.items()
            if len(normalized_dict.get(column, "")) > limit
        ]
        for column in too_long:
            errors.append(
                FieldErrorDetail(
                    field=f"row[{row_num}].{column}",
                    reason=f"At most {_TEXT_LIMITS[column]} characters",
                )
            )
        if too_long:
            continue

        mode = normalized_dict.get("mode", "").lower()
        origin_ns = normalized_dict.get("origin_namespace", "").upper()
        origin_code = normalized_dict.get("origin_code", "").upper()
        dest_ns = normalized_dict.get("destination_namespace", "").upper()
        dest_code = normalized_dict.get("destination_code", "").upper()
        service = normalized_dict.get("service", "STANDARD").upper() or "STANDARD"
        basis = normalized_dict.get("basis", "").lower()
        currency = normalized_dict.get("currency", "").upper()

        if not rate_ref or not carrier_ref:
            errors.append(
                FieldErrorDetail(
                    field=f"row[{row_num}].rate_ref",
                    reason="rate_ref and carrier_ref are required",
                )
            )
            continue
        if mode not in SUPPORTED_MODES:
            errors.append(
                FieldErrorDetail(
                    field=f"row[{row_num}].mode", reason=f"Unsupported mode: {mode}"
                )
            )
        if origin_ns not in SUPPORTED_NAMESPACES or not origin_code:
            errors.append(
                FieldErrorDetail(
                    field=f"row[{row_num}].origin_namespace",
                    reason=f"Unsupported origin namespace or empty code: {origin_ns}",
                )
            )
        if dest_ns not in SUPPORTED_NAMESPACES or not dest_code:
            errors.append(
                FieldErrorDetail(
                    field=f"row[{row_num}].destination_namespace",
                    reason=f"Unsupported destination namespace or empty code: {dest_ns}",
                )
            )
        if basis not in SUPPORTED_BASES:
            errors.append(
                FieldErrorDetail(
                    field=f"row[{row_num}].basis", reason=f"Unsupported basis: {basis}"
                )
            )
        if currency not in SUPPORTED_CURRENCIES:
            errors.append(
                FieldErrorDetail(
                    field=f"row[{row_num}].currency", reason=f"Unsupported currency: {currency}"
                )
            )

        min_qty = _parse_decimal(
            normalized_dict.get("min_qty", ""),
            row_num=row_num,
            field="min_qty",
            allow_zero=True,
            errors=errors,
        )
        max_qty = _parse_decimal(
            normalized_dict.get("max_qty", ""),
            row_num=row_num,
            field="max_qty",
            allow_zero=False,
            errors=errors,
        )
        unit_amount = _parse_decimal(
            normalized_dict.get("unit_amount", ""),
            row_num=row_num,
            field="unit_amount",
            allow_zero=False,
            errors=errors,
        )
        min_charge = _parse_decimal(
            normalized_dict.get("minimum_charge", "0"),
            row_num=row_num,
            field="minimum_charge",
            allow_zero=True,
            errors=errors,
        )

        if min_qty is not None and max_qty is not None and min_qty > max_qty:
            errors.append(
                FieldErrorDetail(
                    field=f"row[{row_num}].min_qty",
                    reason="min_qty cannot exceed max_qty",
                )
            )

        eff_from: date | None = None
        eff_to: date | None = None
        try:
            eff_from = date.fromisoformat(normalized_dict.get("effective_from", ""))
        except ValueError:
            errors.append(
                FieldErrorDetail(
                    field=f"row[{row_num}].effective_from", reason="Invalid ISO date"
                )
            )
        try:
            eff_to = date.fromisoformat(normalized_dict.get("effective_to", ""))
        except ValueError:
            errors.append(
                FieldErrorDetail(
                    field=f"row[{row_num}].effective_to", reason="Invalid ISO date"
                )
            )
        if eff_from is not None and eff_to is not None and eff_from > eff_to:
            errors.append(
                FieldErrorDetail(
                    field=f"row[{row_num}].effective_to",
                    reason="effective_from cannot be after effective_to",
                )
            )

        priority_raw = normalized_dict.get("priority", "") or "100"
        try:
            priority = int(priority_raw)
            if abs(priority) > _MAX_PRIORITY:
                raise ValueError("out of range")
        except ValueError:
            errors.append(
                FieldErrorDetail(field=f"row[{row_num}].priority", reason="Invalid integer")
            )
            priority = 100

        surcharge_ref = normalized_dict.get("surcharge_rule_ref", "") or None
        divisor_ref = normalized_dict.get("volumetric_divisor_ref", "") or None
        if surcharge_ref and known_rule_refs.get(surcharge_ref) != "surcharge":
            errors.append(
                FieldErrorDetail(
                    field=f"row[{row_num}].surcharge_rule_ref",
                    reason=f"Not an approved surcharge rule: {surcharge_ref}",
                )
            )
        if divisor_ref and known_rule_refs.get(divisor_ref) != "volumetric":
            errors.append(
                FieldErrorDetail(
                    field=f"row[{row_num}].volumetric_divisor_ref",
                    reason=f"Not an approved volumetric rule: {divisor_ref}",
                )
            )

        if (
            min_qty is not None
            and max_qty is not None
            and unit_amount is not None
            and min_charge is not None
            and eff_from is not None
            and eff_to is not None
            and mode in SUPPORTED_MODES
            and origin_ns in SUPPORTED_NAMESPACES
            and dest_ns in SUPPORTED_NAMESPACES
            and basis in SUPPORTED_BASES
            and currency in SUPPORTED_CURRENCIES
        ):
            row_numbers.append(row_num)
            parsed_rows.append(
                ParsedRateRow(
                    rate_ref=rate_ref,
                    carrier_ref=carrier_ref,
                    mode=mode,
                    origin_namespace=origin_ns,
                    origin_code=origin_code,
                    destination_namespace=dest_ns,
                    destination_code=dest_code,
                    service=service,
                    basis=basis,
                    min_qty=min_qty,
                    max_qty=max_qty,
                    currency=currency,
                    unit_amount=unit_amount,
                    minimum_charge=min_charge,
                    effective_from=eff_from,
                    effective_to=eff_to,
                    priority=priority,
                    surcharge_rule_ref=surcharge_ref,
                    volumetric_divisor_ref=divisor_ref,
                )
            )

    if not parsed_rows and not errors:
        errors.append(FieldErrorDetail(field="csv_content", reason="No data rows found in CSV"))

    # Check overlapping same-priority bands across identical lane/service/basis/currency
    _detect_overlapping_bands(row_numbers, parsed_rows, errors=errors)

    canonical_payload = json.dumps(
        [
            {
                "rate_ref": r.rate_ref,
                "carrier_ref": r.carrier_ref,
                "mode": r.mode,
                "origin_namespace": r.origin_namespace,
                "origin_code": r.origin_code,
                "destination_namespace": r.destination_namespace,
                "destination_code": r.destination_code,
                "service": r.service,
                "basis": r.basis,
                "min_qty": str(r.min_qty),
                "max_qty": str(r.max_qty),
                "currency": r.currency,
                "unit_amount": str(r.unit_amount),
                "minimum_charge": str(r.minimum_charge),
                "effective_from": r.effective_from.isoformat(),
                "effective_to": r.effective_to.isoformat(),
                "priority": r.priority,
                "surcharge_rule_ref": r.surcharge_rule_ref,
                "volumetric_divisor_ref": r.volumetric_divisor_ref,
            }
            for r in parsed_rows
        ],
        sort_keys=True,
    )
    content_hash = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()
    return RateImportParseResult(
        rows=parsed_rows, content_hash=content_hash, errors=_limit_errors(errors)
    )


def _detect_overlapping_bands(
    row_numbers: list[int],
    rows: list[ParsedRateRow],
    *,
    errors: list[FieldErrorDetail],
) -> None:
    grouped: dict[
        tuple[str, str, str, str, str, str, str, str, int],
        list[tuple[int, ParsedRateRow]],
    ] = {}
    for idx, row in zip(row_numbers, rows, strict=True):
        key = (
            row.mode,
            row.origin_namespace,
            row.origin_code,
            row.destination_namespace,
            row.destination_code,
            row.service,
            row.basis,
            row.currency,
            row.priority,
        )
        grouped.setdefault(key, []).append((idx, row))

    for group_rows in grouped.values():
        # Sorted by lower bound, so the inner loop stops at the first band beyond this one.
        group_rows.sort(key=lambda item: item[1].min_qty)
        for i, (num_i, row_i) in enumerate(group_rows):
            for num_j, row_j in group_rows[i + 1 :]:
                if row_j.min_qty > row_i.max_qty:
                    break
                dates_overlap = (
                    row_i.effective_from <= row_j.effective_to
                    and row_j.effective_from <= row_i.effective_to
                )
                if not dates_overlap:
                    continue
                if len(errors) > MAX_REPORTED_ERRORS:
                    return
                (num_a, row_a), (num_b, _) = sorted(
                    [(num_i, row_i), (num_j, row_j)], key=lambda item: item[0]
                )
                errors.append(
                    FieldErrorDetail(
                        field=f"row[{num_b}].min_qty",
                        reason=(
                            f"Overlaps with row[{num_a}] ({row_a.rate_ref}) "
                            "on identical priority, effective dates, and quantity band"
                        ),
                    )
                )
