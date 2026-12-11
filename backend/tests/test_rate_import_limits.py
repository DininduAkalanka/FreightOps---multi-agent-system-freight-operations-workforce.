"""FR-11/SEC-05: rate files are bounded, and bad cells are reported rather than stored."""

from __future__ import annotations

import time

import pytest
from app.rates.importer import (
    MAX_RATE_ROWS,
    MAX_REPORTED_ERRORS,
    RateImportParseResult,
    parse_and_validate_rate_csv,
)

_HEADER = (
    "rate_ref,carrier_ref,mode,origin_namespace,origin_code,destination_namespace,"
    "destination_code,service,basis,min_qty,max_qty,currency,unit_amount,minimum_charge,"
    "effective_from,effective_to,priority"
)


def _row(**changes: str) -> str:
    cells = {
        "rate_ref": "R1",
        "carrier_ref": "C1",
        "mode": "air",
        "origin_namespace": "IATA",
        "origin_code": "FRA",
        "destination_namespace": "IATA",
        "destination_code": "ORD",
        "service": "STANDARD",
        "basis": "per_kg",
        "min_qty": "0",
        "max_qty": "100",
        "currency": "USD",
        "unit_amount": "3.00",
        "minimum_charge": "0",
        "effective_from": "2026-01-01",
        "effective_to": "2026-12-31",
        "priority": "100",
    }
    return ",".join((cells | changes).values())


def _parse(*rows: str) -> RateImportParseResult:
    return parse_and_validate_rate_csv("\n".join([_HEADER, *rows]), known_rule_refs=set())


def test_the_largest_storable_values_are_accepted() -> None:
    result = _parse(
        _row(unit_amount="99999999999999.123456", max_qty="999999999999.1234"),
        _row(destination_code="JFK", unit_amount="3.0000000000", rate_ref="R" * 64),
    )
    assert result.errors == []
    assert len(result.rows) == 2


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("unit_amount", "3.1234567"),
        ("unit_amount", "100000000000000"),
        ("unit_amount", "1E+999999"),
        ("unit_amount", "1E-999999"),
        ("unit_amount", "9" * 5000),
        ("minimum_charge", "0.0000001"),
        ("max_qty", "1.00001"),
        ("rate_ref", "R" * 65),
        ("origin_code", "X" * 33),
        ("service", "S" * 65),
        ("priority", "2147483648"),
        ("priority", "9" * 5000),
    ],
)
def test_values_that_cannot_be_stored_exactly_are_reported(column: str, value: str) -> None:
    result = _parse(_row(**{column: value}))
    assert [error.field for error in result.errors] == [f"row[2].{column}"]


def test_an_overlap_names_the_rows_in_the_file() -> None:
    # Row 2 is rejected, which must not shift the numbers reported for rows 3 and 4.
    result = _parse(
        _row(currency="XYZ"),
        _row(rate_ref="A", min_qty="50", max_qty="200"),
        _row(rate_ref="B", min_qty="0", max_qty="60"),
    )
    assert [error.field for error in result.errors] == ["row[2].currency", "row[4].min_qty"]
    assert "row[3] (A)" in result.errors[1].reason


def test_bands_that_do_not_overlap_are_accepted() -> None:
    assert _parse(_row(), _row(min_qty="100.0001", max_qty="200")).errors == []
    # The same band in a different period or at a different priority is not a conflict.
    assert (
        _parse(
            _row(effective_to="2026-06-30"),
            _row(effective_from="2026-07-01"),
            _row(priority="50"),
        ).errors
        == []
    )


@pytest.mark.parametrize("content", ["a\x00b", f'{_HEADER}\n"{"x" * 200_000}"'])
def test_unreadable_files_are_refused(content: str) -> None:
    result = parse_and_validate_rate_csv(content, known_rule_refs=set())
    assert [error.field for error in result.errors] == ["csv_content"]
    assert result.rows == []


def test_the_row_limit_is_enforced() -> None:
    result = _parse(*[_row(rate_ref=f"R{n}") for n in range(MAX_RATE_ROWS + 1)])
    assert result.rows == []
    assert str(MAX_RATE_ROWS) in result.errors[0].reason


def test_a_file_of_conflicting_rows_is_checked_quickly_and_reported_briefly() -> None:
    rows = [_row(rate_ref=f"R{n}") for n in range(MAX_RATE_ROWS)]
    started = time.perf_counter()
    result = _parse(*rows)
    assert time.perf_counter() - started < 10
    assert len(result.errors) == MAX_REPORTED_ERRORS + 1
    assert result.errors[-1].field == "csv_content"
