"""Build token-budgeted context from retrieved notebook chunks."""

import logging
import re
import time
from typing import Any

from app.core.logger import log_event
from app.core.metrics import metrics_collector
from app.rag.evidence_ledger import (
    EvidenceChunk,
    EvidenceLedger,
    extract_evidence_spans,
)

logger = logging.getLogger(__name__)


def _opt_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _opt_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    return value if isinstance(value, int) else None


def _truncate_text(text: str, max_chars: int) -> str:
    """Truncate text within max_chars, preferring a line boundary when available."""
    if len(text) <= max_chars:
        return text
    newline_idx = text.rfind("\n", 0, max_chars)
    if newline_idx > 0:
        line_safe = text[:newline_idx].rstrip()
        if line_safe:
            return line_safe
    return text[:max_chars].rstrip()


def _make_evidence_chunk(
    ref: str,
    metadata: dict[str, Any],
    text: str,
    *,
    truncated: bool,
) -> EvidenceChunk:
    content_type = str(metadata.get("content_type", "source"))
    if content_type == "note":
        return EvidenceChunk(
            ref=ref,
            content_type="note",
            source_id=None,
            note_id=_opt_str(metadata.get("note_id")),
            filename=None,
            title=_opt_str(metadata.get("title")),
            page=None,
            chunk_index=_opt_int(metadata.get("chunk_index")),
            text=text,
            spans=extract_evidence_spans(text),
            truncated=truncated,
        )
    raw_page = metadata.get("page")
    page: int | str | None = (
        raw_page if isinstance(raw_page, (int, str)) and not isinstance(raw_page, bool) else None
    )
    if isinstance(page, str):
        page = page.strip() or None
    return EvidenceChunk(
        ref=ref,
        content_type=content_type,
        source_id=_opt_str(metadata.get("source_id")),
        note_id=None,
        filename=_opt_str(metadata.get("filename")),
        title=None,
        page=page,
        chunk_index=_opt_int(metadata.get("chunk_index")),
        text=text,
        spans=extract_evidence_spans(text),
        truncated=truncated,
    )


class ContextBuilder:
    """Format retrieved chunks into context for an LLM."""

    def __init__(self, max_tokens: int = 2500) -> None:
        if max_tokens <= 0:
            raise ValueError("max_tokens must be greater than zero.")

        self.max_tokens = max_tokens

    @staticmethod
    def _estimate_tokens(text: str) -> int:
        """Approximate token count; actual counts depend on the LLM tokenizer."""
        return max(1, (len(text) + 3) // 4)

    @staticmethod
    def _sanitize_header_value(value: Any) -> str:
        """Flatten newlines, control chars, and brackets so metadata cannot forge headers."""
        text = str(value)
        text = re.sub(r"[\r\n\t\[\]\x00-\x1f\x7f]+", " ", text)
        return " ".join(text.split()) or "Unknown"

    def build_context(
        self,
        chunks: list[dict],
        notebook_id: Any | None = None,
    ) -> str:
        """Format PDF sources and notes within the estimated token budget."""
        context, _ = self.build_context_with_ledger(chunks, notebook_id=notebook_id)
        return context

    def build_context_with_ledger(
        self,
        chunks: list[dict],
        notebook_id: Any | None = None,
    ) -> tuple[str, EvidenceLedger]:
        """Format context and return a request-scoped ledger of included/truncated/dropped chunks."""
        t0 = time.perf_counter()
        context_parts: list[str] = []
        included_chunks: list[EvidenceChunk] = []
        truncated_refs: list[str] = []
        dropped_refs: list[str] = []
        used_tokens = 0
        chunks_considered = len(chunks)
        chunks_selected = 0
        ref_counter = 0
        budget_exhausted = False

        for chunk in chunks:
            text = chunk.get("text")
            metadata = chunk.get("metadata") or {}

            if not isinstance(text, str) or not text.strip():
                continue

            ref_counter += 1
            ref = f"C{ref_counter}"
            if budget_exhausted:
                dropped_refs.append(ref)
                continue

            cleaned_text = text.strip()
            content_type = metadata.get("content_type", "source")

            if content_type == "note":
                title = self._sanitize_header_value(metadata.get("title", "Untitled note"))
                note_id = self._sanitize_header_value(metadata.get("note_id", "Unknown"))
                header = f"[Note: {title} | Note ID: {note_id}]"
            else:
                page = self._sanitize_header_value(metadata.get("page", "Unknown"))
                source_id = self._sanitize_header_value(metadata.get("source_id", "Unknown"))
                filename = metadata.get("filename")

                if filename:
                    safe_filename = self._sanitize_header_value(filename)
                    header = f"[Source: {safe_filename} | Page: {page}]"
                else:
                    header = f"[Source ID: {source_id} | Page: {page}]"

            section = f"{header}\n{cleaned_text}"
            section_tokens = self._estimate_tokens(section)

            if used_tokens + section_tokens > self.max_tokens:
                remaining_tokens = self.max_tokens - used_tokens
                budget_exhausted = True

                if remaining_tokens <= self._estimate_tokens(header):
                    dropped_refs.append(ref)
                    continue

                max_chars = (
                    remaining_tokens - self._estimate_tokens(header)
                ) * 4

                shortened_text = _truncate_text(cleaned_text, max_chars)

                if shortened_text:
                    context_parts.append(f"{header}\n{shortened_text}")
                    included_chunks.append(
                        _make_evidence_chunk(ref, metadata, shortened_text, truncated=True)
                    )
                    truncated_refs.append(ref)
                    chunks_selected += 1
                else:
                    dropped_refs.append(ref)

                continue

            context_parts.append(section)
            included_chunks.append(
                _make_evidence_chunk(ref, metadata, cleaned_text, truncated=False)
            )
            used_tokens += section_tokens
            chunks_selected += 1

        ledger = EvidenceLedger(
            chunks=tuple(included_chunks),
            truncated_refs=tuple(truncated_refs),
            dropped_refs=tuple(dropped_refs),
        )
        final_context = "\n\n---\n\n".join(context_parts)
        duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        char_count = len(final_context)
        estimated_tokens = self._estimate_tokens(final_context) if final_context else 0

        resolved_nb_id = notebook_id
        if resolved_nb_id is None and chunks:
            resolved_nb_id = (chunks[0].get("metadata") or {}).get("notebook_id")

        metrics_collector.record_context_construction(
            duration_ms=duration_ms,
            token_estimate=estimated_tokens,
            success=True,
        )

        log_event(
            logger,
            event="context_construction",
            status="completed",
            duration_ms=duration_ms,
            notebook_id=resolved_nb_id,
            chunks_considered=chunks_considered,
            chunks_selected=chunks_selected,
            character_count=char_count,
            estimated_tokens=estimated_tokens,
            token_budget=self.max_tokens,
            evidence_chunk_count=len(ledger.chunks),
            evidence_truncated_count=len(ledger.truncated_refs),
            evidence_dropped_count=len(ledger.dropped_refs),
        )

        return final_context, ledger
