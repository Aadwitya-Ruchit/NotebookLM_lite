"""Deterministic metadata and inline citation validator for RAG evaluation."""

from typing import Any

from app.rag.citation_validator import validate_inline_citations
from app.schemas.chat import SourceReference

INLINE_CITATION_VALIDATION_SUPPORTED = True


def normalize_citation(citation: SourceReference | dict[str, Any]) -> SourceReference:
    """Coerce a dict or SourceReference into a validated SourceReference instance."""
    if isinstance(citation, SourceReference):
        return citation
    return SourceReference(**citation)


def _extract_retrieved_sets(
    retrieved_chunks: list[dict[str, Any]],
) -> tuple[set[tuple[str, str]], set[str], set[str]]:
    """Build lookup sets of valid (source_id, page), source_ids, and note_ids."""
    valid_sources: set[tuple[str, str]] = set()
    valid_source_ids: set[str] = set()
    valid_notes: set[str] = set()

    for chunk in retrieved_chunks:
        metadata = chunk.get("metadata") or {}
        content_type = metadata.get("content_type", "source")

        if content_type == "note":
            note_id = metadata.get("note_id")
            if note_id is not None and str(note_id).strip():
                valid_notes.add(str(note_id))
        else:
            source_id = metadata.get("source_id")
            page = metadata.get("page")
            if source_id is not None and str(source_id).strip():
                valid_source_ids.add(str(source_id))
                if page is not None and str(page).strip():
                    valid_sources.add((str(source_id), str(page)))

    return valid_sources, valid_source_ids, valid_notes


def validate_citations(
    citations: list[SourceReference | dict[str, Any]],
    retrieved_chunks: list[dict[str, Any]],
    *,
    allow_duplicates: bool = False,
    answer_text: str | None = None,
) -> dict[str, Any]:
    """Validate returned citation metadata against retrieved chunks.

    Checks:
    - Citation type is 'source' or 'note'.
    - Required identifiers (source_id + page for PDFs; note_id for notes) are present.
    - Identifiers and page numbers match chunks present in `retrieved_chunks`.
    - Duplicate citations are detected and handled consistently.
    """
    valid_sources, valid_source_ids, valid_notes = _extract_retrieved_sets(
        retrieved_chunks
    )

    valid_citations: list[SourceReference] = []
    invalid_citations: list[dict[str, Any]] = []
    duplicate_citations: list[SourceReference] = []
    errors: list[str] = []
    seen_keys: set[tuple[str, ...]] = set()

    for raw_citation in citations:
        try:
            ref = normalize_citation(raw_citation)
        except Exception as exc:
            reason = f"Malformed citation object: {exc}"
            invalid_citations.append({"citation": raw_citation, "reason": reason})
            errors.append(reason)
            continue

        if ref.type == "source":
            if not ref.source_id or not str(ref.source_id).strip():
                reason = "Missing source_id in PDF citation."
                invalid_citations.append({"citation": ref, "reason": reason})
                errors.append(reason)
                continue

            if ref.page is None or not str(ref.page).strip():
                reason = f"Missing page number for source_id={ref.source_id}."
                invalid_citations.append({"citation": ref, "reason": reason})
                errors.append(reason)
                continue

            source_id_str = str(ref.source_id)
            page_str = str(ref.page)
            key = ("source", source_id_str, page_str)

            if (source_id_str, page_str) not in valid_sources:
                if source_id_str in valid_source_ids:
                    reason = (
                        f"Page mismatch for source_id={source_id_str}: "
                        f"page={page_str} was not retrieved."
                    )
                else:
                    reason = (
                        f"Source citation source_id={source_id_str}, "
                        f"page={page_str} was not in retrieved chunks."
                    )
                invalid_citations.append({"citation": ref, "reason": reason})
                errors.append(reason)
                continue

        elif ref.type == "note":
            if not ref.note_id or not str(ref.note_id).strip():
                reason = "Missing note_id in note citation."
                invalid_citations.append({"citation": ref, "reason": reason})
                errors.append(reason)
                continue

            note_id_str = str(ref.note_id)
            key = ("note", note_id_str)

            if note_id_str not in valid_notes:
                reason = f"Note citation note_id={note_id_str} was not in retrieved chunks."
                invalid_citations.append({"citation": ref, "reason": reason})
                errors.append(reason)
                continue

        else:
            reason = f"Unsupported citation type: {ref.type}"
            invalid_citations.append({"citation": ref, "reason": reason})
            errors.append(reason)
            continue

        if key in seen_keys:
            duplicate_citations.append(ref)
            if not allow_duplicates:
                reason = f"Duplicate citation detected for key={key}."
                invalid_citations.append({"citation": ref, "reason": reason})
                errors.append(reason)
            continue

        seen_keys.add(key)
        valid_citations.append(ref)

    inline_result = (
        validate_inline_citations(answer_text, retrieved_chunks)
        if answer_text is not None
        else None
    )
    if inline_result is not None and not inline_result["is_valid"]:
        errors.extend(inline_result["errors"])

    return {
        "is_valid": len(errors) == 0,
        "total_citations": len(citations),
        "valid_count": len(valid_citations),
        "invalid_count": len(invalid_citations),
        "duplicate_count": len(duplicate_citations),
        "valid_citations": valid_citations,
        "invalid_citations": invalid_citations,
        "duplicate_citations": duplicate_citations,
        "errors": errors,
        "inline_validation_supported": INLINE_CITATION_VALIDATION_SUPPORTED,
        "inline_validation": inline_result,
    }
