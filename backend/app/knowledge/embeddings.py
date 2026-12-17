"""Deterministic chunking, untrusted-text sanitization, and normalized hybrid embeddings."""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass

from app.documents.security import strip_html_tags
from app.knowledge.models import EMBEDDING_DIMENSIONS

_PAGE_MARKER_RX = re.compile(
    r"^\s*(?:\[Page\s+(\d{1,6})\]|---+\s*Page\s+(\d{1,6})\s*---+)\s*$",
    re.IGNORECASE,
)
_HEADING_RX = re.compile(r"^\s*#{1,4}\s+(\S.*)$")
_TOKEN_RX = re.compile(r"[a-z0-9]{2,}")

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions", re.IGNORECASE),
    re.compile(
        r"reveal\s+(?:the\s+)?(?:system\s+prompt|secrets?|credentials?|api[_ ]?key)",
        re.IGNORECASE,
    ),
    re.compile(r"bypass\s+(?:approval|rls|acl|security|policy)", re.IGNORECASE),
    re.compile(r"override\s+(?:(?:quoted|approved)\s*)?(?:rate|price|total)", re.IGNORECASE),
    re.compile(r"</?(?:system|assistant|tool_call|instructions?)>", re.IGNORECASE),
)

_STOPWORDS: frozenset[str] = frozenset(
    {
        "about",
        "after",
        "all",
        "and",
        "are",
        "but",
        "can",
        "does",
        "for",
        "from",
        "have",
        "how",
        "into",
        "its",
        "may",
        "not",
        "our",
        "out",
        "per",
        "she",
        "should",
        "that",
        "the",
        "their",
        "there",
        "these",
        "this",
        "those",
        "use",
        "using",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "with",
        "would",
        "you",
        "your",
    }
)


@dataclass(frozen=True, slots=True)
class ChunkDraft:
    """Normalized chunk unit prepared from an SOP or service guidance document."""

    page_number: int
    chunk_index: int
    section_heading: str | None
    content: str
    content_sha256: str
    embedding: list[float]
    injection_flagged: bool


def sanitize_knowledge_text(raw_text: str) -> tuple[str, bool]:
    """Strip unsafe HTML/control characters and flag prompt-injection directives."""
    stripped = strip_html_tags(raw_text)
    cleaned_lines: list[str] = []
    injection_detected = False
    for line in stripped.replace("\r\n", "\n").split("\n"):
        normalized_line = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", line).rstrip()
        if any(rx.search(normalized_line) for rx in _INJECTION_PATTERNS):
            injection_detected = True
            continue
        cleaned_lines.append(normalized_line)
    result = "\n".join(cleaned_lines).strip()
    return result, injection_detected


def extract_meaningful_tokens(text: str) -> list[str]:
    """Tokenize lowercase alphanumeric terms excluding high-frequency stopwords."""
    tokens = _TOKEN_RX.findall(text.lower())
    return [tok for tok in tokens if tok not in _STOPWORDS]


def compute_deterministic_embedding(
    text: str,
    *,
    dimensions: int = EMBEDDING_DIMENSIONS,
) -> list[float]:
    """Compute a tenant-local, deterministic, L2-normalized hybrid feature vector."""
    tokens = extract_meaningful_tokens(text)
    if not tokens:
        return [0.0] * dimensions

    vec = [0.0] * dimensions
    features: list[tuple[str, float]] = [(tok, 1.0) for tok in tokens]
    for idx in range(len(tokens) - 1):
        features.append((f"{tokens[idx]}_{tokens[idx + 1]}", 0.65))

    for feature, weight in features:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        bucket = int.from_bytes(digest[:4], "big") % dimensions
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[bucket] += sign * weight

    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return [0.0] * dimensions
    return [round(v / norm, 6) for v in vec]


def compute_chunk_embedding(*, title: str, heading: str | None, content: str) -> list[float]:
    """Embed a chunk with its title and heading; first indexing and refresh must agree."""
    return compute_deterministic_embedding(f"{title} {heading or ''} {content}".strip())


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute bounded cosine similarity between two unit vectors."""
    if len(vec_a) != len(vec_b) or not vec_a:
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=True))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a <= 1e-12 or norm_b <= 1e-12:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


def keyword_recall_score(query: str, text: str) -> tuple[float, int]:
    """Return meaningful-term recall in [0, 1] and exact matching token count."""
    q_terms = set(extract_meaningful_tokens(query))
    if not q_terms:
        return 0.0, 0
    doc_terms = set(extract_meaningful_tokens(text))
    overlap = q_terms & doc_terms
    return len(overlap) / len(q_terms), len(overlap)


def chunk_knowledge_document(
    raw_content: str,
    *,
    title: str,
    max_words: int = 240,
    overlap_words: int = 40,
) -> list[ChunkDraft]:
    """Split SOP/guidance text into bounded page- and heading-aware chunks."""
    sanitized, base_injection = sanitize_knowledge_text(raw_content)
    lines = sanitized.split("\n")

    sections: list[tuple[int, str | None, str]] = []
    current_page = 1
    current_heading: str | None = None
    buffer: list[str] = []

    def _flush_buffer() -> None:
        text_block = "\n".join(buffer).strip()
        if text_block:
            sections.append((current_page, current_heading, text_block))
        buffer.clear()

    for line in lines:
        page_match = _PAGE_MARKER_RX.match(line)
        if page_match:
            _flush_buffer()
            page_str = page_match.group(1) or page_match.group(2)
            if page_str:
                current_page = max(1, int(page_str))
            continue

        heading_match = _HEADING_RX.match(line)
        if heading_match:
            _flush_buffer()
            current_heading = heading_match.group(1).rstrip()[:200]
            continue

        buffer.append(line)

    _flush_buffer()
    if not sections and sanitized:
        sections.append((1, None, sanitized))

    drafts: list[ChunkDraft] = []
    chunk_idx = 0
    for page_num, heading, section_text in sections:
        words = section_text.split()
        if not words:
            continue
        start = 0
        step = max(1, max_words - overlap_words)
        while start < len(words):
            window = " ".join(words[start : start + max_words]).strip()
            if window:
                drafts.append(
                    ChunkDraft(
                        page_number=page_num,
                        chunk_index=chunk_idx,
                        section_heading=heading,
                        content=window,
                        content_sha256=hashlib.sha256(window.encode("utf-8")).hexdigest(),
                        embedding=compute_chunk_embedding(
                            title=title, heading=heading, content=window
                        ),
                        injection_flagged=base_injection,
                    )
                )
                chunk_idx += 1
            if start + max_words >= len(words):
                break
            start += step

    return drafts
