"""Build token-budgeted context from retrieved notebook chunks."""

import logging
import re
import time
from typing import Any

from app.core.logger import log_event
from app.core.metrics import metrics_collector

logger = logging.getLogger(__name__)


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
        t0 = time.perf_counter()
        context_parts: list[str] = []
        used_tokens = 0
        chunks_considered = len(chunks)
        chunks_selected = 0

        for chunk in chunks:
            text = chunk.get("text")
            metadata = chunk.get("metadata") or {}

            if not isinstance(text, str) or not text.strip():
                continue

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

            section = f"{header}\n{text.strip()}"
            section_tokens = self._estimate_tokens(section)

            if used_tokens + section_tokens > self.max_tokens:
                remaining_tokens = self.max_tokens - used_tokens

                if remaining_tokens <= self._estimate_tokens(header):
                    break

                max_chars = (
                    remaining_tokens - self._estimate_tokens(header)
                ) * 4

                shortened_text = text.strip()[:max_chars].rstrip()

                if shortened_text:
                    context_parts.append(f"{header}\n{shortened_text}")
                    chunks_selected += 1

                break

            context_parts.append(section)
            used_tokens += section_tokens
            chunks_selected += 1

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
        )

        return final_context
