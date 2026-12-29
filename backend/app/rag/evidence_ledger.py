"""Request-scoped evidence ledger and deterministic quote verification."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EvidenceSpan:
    """Line or bullet span with offsets relative to EvidenceChunk.text."""

    text: str
    start: int
    end: int


@dataclass(frozen=True)
class EvidenceChunk:
    """Single retrieved chunk actually included in LLM context."""

    ref: str
    content_type: str
    source_id: str | None
    note_id: str | None
    filename: str | None
    title: str | None
    page: int | str | None
    chunk_index: int | None
    text: str
    spans: tuple[EvidenceSpan, ...]
    truncated: bool = False


@dataclass(frozen=True)
class EvidenceLedger:
    """Immutable per-request record of included, truncated, and dropped chunks."""

    chunks: tuple[EvidenceChunk, ...] = ()
    truncated_refs: tuple[str, ...] = ()
    dropped_refs: tuple[str, ...] = ()


def normalize_evidence_text(text: str) -> str:
    """Collapse whitespace runs and lowercase for deterministic substring checks."""
    return " ".join(text.split()).lower()


def extract_evidence_spans(text: str) -> tuple[EvidenceSpan, ...]:
    """Extract non-empty line/bullet spans with offsets into the exact raw text."""
    spans: list[EvidenceSpan] = []
    offset = 0

    for raw_line in text.splitlines(keepends=True):
        line_no_eol = raw_line.rstrip("\r\n")
        lstrip_len = len(line_no_eol) - len(line_no_eol.lstrip())
        stripped = line_no_eol.strip()
        if stripped:
            start = offset + lstrip_len
            end = start + len(stripped)
            spans.append(EvidenceSpan(text=text[start:end], start=start, end=end))
        offset += len(raw_line)

    return tuple(spans)


def verify_quote_in_ledger(ref: str, quote: str, ledger: EvidenceLedger) -> bool:
    """Verify quote appears inside the exact referenced ledger chunk only."""
    if not ref or not isinstance(quote, str):
        return False

    normalized_quote = normalize_evidence_text(quote)
    if not normalized_quote or ref in ledger.dropped_refs:
        return False

    chunk = next((item for item in ledger.chunks if item.ref == ref), None)
    if chunk is None:
        return False

    return normalized_quote in normalize_evidence_text(chunk.text)
