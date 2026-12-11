"""SEC-05/TC-35: hostile email and knowledge text can neither stall nor crash processing."""

from __future__ import annotations

import re
import time
import uuid
from typing import Any

import pytest
from app.documents.security import _strip_active_elements, scrub_email_html, strip_html_tags
from app.inquiries.gateway import MockModelGatewayAdapter
from app.knowledge.embeddings import chunk_knowledge_document, sanitize_knowledge_text

_MAX_WEBHOOK_TEXT = 200_000
_MAX_SCRUBBED_TEXT = 20_000

# The previous expressions: correct on ordinary text, but quadratic on hostile text.
_REFERENCE_ELEMENT_RX = re.compile(r"(?is)<(script|style)\b[^>]*>.*?</\1>")
_REFERENCE_TAG_RX = re.compile(r"(?s)<[^>]+>")


def _filled(unit: str, length: int, ending: str = "") -> str:
    return (unit * (length // len(unit) + 1))[: length - len(ending)] + ending


def _fields(body: str) -> dict[str, Any]:
    result = MockModelGatewayAdapter().classify_and_extract_inquiry(
        email_id=uuid.uuid4(), subject="Rate request", body_text=body
    )
    fields: dict[str, Any] = result.raw_payload["fields"]
    return fields


@pytest.mark.parametrize(
    "text",
    [
        "plain text",
        "a<b>c</b>d",
        "1 < 2 and 3 > 2",
        "<>x<><b>y",
        "<<b>>z<",
        "open <a href='x",
        "line\n<br\n/>break",
        "a<script>bad()</script>b<style>x{}</style>c",
        "<SCRIPT src=x>bad</Script>tail",
        "<script>never closed <b>bold</b>",
        "<style>never closed <script>bad()</script> tail",
        "<script>a</style></script>b",
        "<script <script>a</script>b</script>",
        "<scripty>kept</scripty>",
        "<script",
    ],
)
def test_html_stripping_matches_the_reference_expressions(text: str) -> None:
    assert strip_html_tags(text) == _REFERENCE_TAG_RX.sub(" ", text)
    assert _strip_active_elements(text) == _REFERENCE_ELEMENT_RX.sub(" ", text)


def test_closing_tags_that_browsers_accept_end_an_element() -> None:
    assert scrub_email_html("a<script>bad()</script >b") == "a b"
    assert scrub_email_html("a<style>bad{}</STYLE\n x>b") == "a b"


@pytest.mark.parametrize(
    ("unit", "ending"),
    [
        ("<", ""),
        ("<a ", ""),
        ("<>", ""),
        ("<script>", ""),
        ("<script", ">"),
        ("<style><script>", ""),
        ("<script></script>", ""),
        ("<script></script", ""),
        ("&#", ""),
        (" ", "x"),
    ],
)
def test_hostile_email_html_is_scrubbed_quickly(unit: str, ending: str) -> None:
    text = _filled(unit, _MAX_WEBHOOK_TEXT, ending)
    started = time.perf_counter()
    scrub_email_html(text)
    assert time.perf_counter() - started < 3


@pytest.mark.parametrize("digits", [8, 5_000, 100_000])
def test_oversized_character_number_does_not_crash_scrubbing(digits: int) -> None:
    assert scrub_email_html(f"before &#{'9' * digits}; after") == "before after"
    assert scrub_email_html("caf&#233; &amp; &#x41;") == "café & A"


@pytest.mark.parametrize(
    "body",
    [
        _filled("1,111", _MAX_SCRUBBED_TEXT, "!"),
        "1" + _filled(",111", _MAX_SCRUBBED_TEXT, "!"),
        _filled("9", _MAX_SCRUBBED_TEXT, " kg"),
        _filled("9", _MAX_SCRUBBED_TEXT, " pallets"),
        _filled("1x", _MAX_SCRUBBED_TEXT),
        "origin" + _filled(" ", _MAX_SCRUBBED_TEXT, "!"),
        "ABC" + _filled(" ", _MAX_SCRUBBED_TEXT, "!"),
    ],
    ids=["commas", "comma-groups", "long-weight", "long-count", "times", "origin", "arrow"],
)
def test_hostile_email_body_is_extracted_quickly(body: str) -> None:
    started = time.perf_counter()
    _fields(body)
    assert time.perf_counter() - started < 3


@pytest.mark.parametrize(
    ("body", "field", "expected"),
    [
        ("350 kg", "gross_weight", "350"),
        ("1,200.5 kg", "gross_weight", "1200.5"),
        ("12,345,678 kg", "gross_weight", "12345678"),
        ("cargo,350 kg", "gross_weight", "350"),
        ("10 cbm", "volume", "10"),
        ("12 pallets", "package_count", 12),
        ("120 x 80 x 100 cm", "dimensions_text", "120 x 80 x 100 cm"),
        # Part of a longer number is never reported as the value.
        ("1,200 cartons", "package_count", None),
        ("1.200,5 kg", "gross_weight", None),
        ("1,111,111,111,111,111 kg", "gross_weight", None),
        ("1234567890 kg", "gross_weight", None),
        ("9" * 5_000 + " pallets", "package_count", None),
    ],
)
def test_email_quantities_are_read_whole_or_not_at_all(
    body: str, field: str, expected: str | int | None
) -> None:
    assert _fields(body)[field]["value"] == expected


@pytest.mark.parametrize(
    "content",
    [
        _filled("<", 100_000),
        "# a" + _filled(" ", 90_000, "b"),
        "override" + _filled(" ", 90_000, "b"),
        f"[Page {'9' * 5_000}]\nGuidance text",
    ],
    ids=["tags", "heading", "override", "page-number"],
)
def test_hostile_knowledge_text_is_chunked_quickly(content: str) -> None:
    started = time.perf_counter()
    chunk_knowledge_document(content, title="Guide")
    assert time.perf_counter() - started < 3


def test_knowledge_headings_and_injection_flags_are_unchanged() -> None:
    (chunk,) = chunk_knowledge_document("##  Customs rules  \nFile on time.", title="Guide")
    assert chunk.section_heading == "Customs rules"
    for text in ("override rate", "override quoted price", "Override approved  total"):
        assert sanitize_knowledge_text(text)[1] is True
    assert sanitize_knowledge_text("override the default")[1] is False
