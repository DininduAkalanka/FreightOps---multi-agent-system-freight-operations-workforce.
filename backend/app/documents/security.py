"""Attachment quarantine scanner, magic-byte MIME check, and HTML sanitizer (SEC-05/06)."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from pathlib import Path

ALLOWED_MIMES: frozenset[str] = frozenset(
    {
        "application/pdf",
        "image/png",
        "image/jpeg",
        "message/rfc822",
        "text/csv",
    }
)

_EXTENSION_MIME_MAP: dict[str, str] = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".eml": "message/rfc822",
    ".csv": "text/csv",
}

# Standard EICAR antivirus test string (synthetic safe fixture for TC-05).
_EICAR_SIGNATURE = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"

_ACTIVE_ELEMENT_OPEN_RX = re.compile(r"(?i)<(script|style)\b")
_ACTIVE_ELEMENT_CLOSE_RX = {
    name: re.compile(rf"(?i)</{name}\b") for name in ("script", "style")
}
# Longer than any valid character number; Python refuses to convert extremely long ones.
_OVERSIZED_ENTITY_RX = re.compile(r"&#[0-9]{8,};?")
_REMOTE_IMG_OR_URL_RX = re.compile(r"(?i)(https?://\S+|javascript:\S+|data:text/html\S*)")


@dataclass(frozen=True)
class ScanVerdict:
    """Result of quarantine byte inspection before any parser/model is invoked."""

    passed: bool
    detected_mime: str
    reason_code: str | None = None
    detail: str = ""


def _strip_active_elements(text: str) -> str:
    """Replace each complete script/style element, including its content, with a space.

    Scans forward only: a regular expression would rescan the rest of the text for every
    unclosed element, so hostile text could take minutes.
    """
    parts: list[str] = []
    kept_from = search_from = 0
    unclosed: set[str] = set()
    while (opening := _ACTIVE_ELEMENT_OPEN_RX.search(text, search_from)) is not None:
        search_from = opening.end()
        name = opening.group(1).lower().replace("\u017f", "s")
        if name in unclosed:
            continue
        tag_end = text.find(">", opening.end())
        if tag_end == -1:
            break
        closing = _ACTIVE_ELEMENT_CLOSE_RX[name].search(text, tag_end + 1)
        # Browsers also accept `</script >`, so the closing tag ends at its own ">".
        element_end = text.find(">", closing.end()) if closing is not None else -1
        if element_end == -1:
            unclosed.add(name)
            continue
        parts += (text[kept_from : opening.start()], " ")
        kept_from = search_from = element_end + 1
    parts.append(text[kept_from:])
    return "".join(parts)


def strip_html_tags(text: str) -> str:
    """Replace each `<...>` tag with a space in a single forward scan."""
    parts: list[str] = []
    kept_from = search_from = 0
    while (start := text.find("<", search_from)) != -1:
        end = text.find(">", start + 1)
        if end == -1:
            break
        search_from = end + 1
        if end == start + 1:
            continue  # "<>" is not a tag.
        parts += (text[kept_from:start], " ")
        kept_from = search_from
    parts.append(text[kept_from:])
    return "".join(parts)


def scrub_email_html(raw_text: str) -> str:
    """Scrub HTML, scripts, styles, and active links into safe plain text (SEC-05, TC-35)."""
    no_tags = strip_html_tags(_strip_active_elements(raw_text))
    unescaped = html.unescape(_OVERSIZED_ENTITY_RX.sub(" ", no_tags))
    no_active_urls = _REMOTE_IMG_OR_URL_RX.sub("[URL_REMOVED]", unescaped)
    return " ".join(no_active_urls.split())[:20000]


def _detect_mime_from_bytes(data: bytes, filename: str) -> str:
    head = data[:1024]
    stripped = head.lstrip()

    if head.startswith(b"MZ") or head.startswith(b"\x7fELF"):
        return "application/x-executable"
    if head.startswith(b"PK\x03\x04") or head.startswith(b"\xd0\xcf\x11\xe0"):
        return "application/zip-or-ole"
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"

    lower_head = stripped[:256].lower()
    if lower_head.startswith((b"<!doctype html", b"<html", b"<script", b"<svg")):
        return "text/html"

    if b"\x00" in data[:4096]:
        return "application/octet-stream"

    try:
        text_sample = data[:8192].decode("utf-8")
    except UnicodeDecodeError:
        return "application/octet-stream"

    lower_sample = text_sample.lower()
    ext = Path(filename).suffix.lower()
    if ext == ".eml" or any(
        hdr in lower_sample for hdr in ("from:", "subject:", "mime-version:")
    ):
        return "message/rfc822"
    if ext == ".csv" or ("," in text_sample and "\n" in text_sample):
        return "text/csv"
    return "text/plain"


def inspect_and_scan_bytes(
    data: bytes,
    *,
    filename: str,
    declared_mime: str,
    max_bytes: int,
) -> ScanVerdict:
    """Enforce size, malware, magic-byte MIME, and encrypted-PDF safety checks (FR-05/TC-05)."""
    size = len(data)
    if size == 0:
        return ScanVerdict(
            passed=False,
            detected_mime="application/octet-stream",
            reason_code="EMPTY_FILE",
            detail="Uploaded file is empty.",
        )
    if size > max_bytes:
        return ScanVerdict(
            passed=False,
            detected_mime="application/octet-stream",
            reason_code="PAYLOAD_TOO_LARGE",
            detail="File exceeds maximum allowed byte limit.",
        )

    if _EICAR_SIGNATURE in data:
        return ScanVerdict(
            passed=False,
            detected_mime="application/octet-stream",
            reason_code="MALWARE_DETECTED",
            detail="Malware test signature detected in quarantined upload.",
        )

    detected_mime = _detect_mime_from_bytes(data, filename)
    if detected_mime not in ALLOWED_MIMES:
        return ScanVerdict(
            passed=False,
            detected_mime=detected_mime,
            reason_code="UNSUPPORTED_OR_UNSAFE_MIME",
            detail=f"Detected media type '{detected_mime}' is not permitted in P0.",
        )

    normalized_declared = declared_mime.strip().lower().split(";", 1)[0]
    if normalized_declared != detected_mime:
        return ScanVerdict(
            passed=False,
            detected_mime=detected_mime,
            reason_code="MIME_MISMATCH",
            detail=(
                f"Declared MIME '{normalized_declared}' does not match "
                f"detected '{detected_mime}'."
            ),
        )

    ext = Path(filename).suffix.lower()
    expected_ext_mime = _EXTENSION_MIME_MAP.get(ext)
    if expected_ext_mime is not None and expected_ext_mime != detected_mime:
        return ScanVerdict(
            passed=False,
            detected_mime=detected_mime,
            reason_code="EXTENSION_MISMATCH",
            detail=f"File extension '{ext}' does not match detected '{detected_mime}'.",
        )

    if detected_mime == "application/pdf" and b"/Encrypt" in data:
        return ScanVerdict(
            passed=False,
            detected_mime=detected_mime,
            reason_code="ENCRYPTED_PDF",
            detail="Encrypted or password-protected PDFs are blocked in P0.",
        )

    return ScanVerdict(passed=True, detected_mime=detected_mime)
