"""Deterministic runtime inline citation validation against retrieved chunks."""

from __future__ import annotations

import re
from typing import Any

from app.rag.evidence_ledger import EvidenceLedger

# Matches strict citation markers instructed in ChatService SYSTEM_PROMPT (plus explicit [Chunk: Cn]).
_STRICT_MARKER_RE = re.compile(
    r"\[(?:Source:\s*(?P<filename>[^|\]]+?)\s*\|\s*Page:\s*(?P<src_page>[^|\]]+?)"
    r"|Source ID:\s*(?P<source_id>[^|\]]+?)\s*\|\s*Page:\s*(?P<id_page>[^|\]]+?)"
    r"|Note:\s*(?P<title>[^|\]]+?)\s*\|\s*Note ID:\s*(?P<note_id>[^|\]]+?)"
    r"|Chunk:\s*(?P<chunk_ref>[^|\]]+?))\]"
)

# Catches any bracketed reference starting with Source/Source ID/Note/Chunk (including malformed ones).
_ANY_REF_RE = re.compile(r"\[(?:Source(?:\s+ID)?|Note|Chunk)\s*:[^\]]*\]", re.IGNORECASE)

_ABSTENTION_PHRASES = (
    "couldn't find",
    "could not find",
    "does not contain",
    "do not contain",
    "doesn't contain",
    "don't contain",
    "does not provide",
    "do not provide",
    "doesn't provide",
    "don't provide",
    "does not specify",
    "do not specify",
    "doesn't specify",
    "don't specify",
    "not enough information",
    "don't have enough information",
    "do not have enough information",
    "not mentioned in",
    "not provided in",
    "insufficient information",
    "cannot answer",
    "unable to answer",
)

_STOPWORDS = {
    "about", "above", "after", "again", "against", "all", "also", "among", "and", "any",
    "are", "because", "been", "before", "being", "below", "between", "both", "but", "can",
    "could", "does", "doing", "done", "down", "during", "each", "either", "else", "even",
    "every", "few", "for", "from", "further", "had", "has", "have", "having", "here",
    "hers", "herself", "him", "himself", "his", "how", "however", "into", "its", "itself",
    "just", "less", "more", "most", "must", "neither", "nor", "not", "now", "off", "once",
    "only", "other", "our", "ours", "out", "over", "own", "same", "she", "should", "some",
    "such", "than", "that", "the", "their", "theirs", "them", "themselves", "then", "there",
    "these", "they", "this", "those", "through", "thus", "too", "under", "until", "very",
    "was", "were", "what", "when", "where", "which", "while", "who", "whom", "why", "will",
    "with", "within", "without", "would", "your", "yours", "using", "used", "uses",
    "based", "default", "minimum", "maximum", "configured", "required", "requires", "ensure",
}

MIN_CLAIM_TERMS = 3
MIN_GROUNDING_OVERLAP = 0.25


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_CLAUSE_SPLIT_RE = re.compile(
    r"\s*;\s*|\s*,\s*(?:but|however|while|though|yet)\s+|\s+(?:but|however)\s+",
    re.IGNORECASE,
)
# Only split an abstention clause on "and"/comma when the trailing fragment looks like a factual clause.
_ABSTENTION_TAIL_SPLIT_RE = re.compile(
    r",\s*(?:and|so|although|though)\s+|\s+and\s+|,\s+",
    re.IGNORECASE,
)
_FACTUAL_VERB_RE = re.compile(
    r"\b(?:is|are|was|were|has|have|had|uses|use|used|requires|require|costs|cost|"
    r"runs|run|supports|support|provides|provide|achieves|achieve|builds|build|"
    r"includes|include|contains|contain|shows|show|states|state|mentions|mention|"
    r"specifies|specify|graduated|completed|works|worked|deployed|implemented|"
    r"created|developed|engineered|hits|hit|lives|born|raised|earns|makes)\b",
    re.IGNORECASE,
)
_FOLLOWUP_INSTRUCTION_RE = re.compile(
    r"^(?:please\s+(?:upload|provide|check|share|clarify|try|add|specify|refer|ask)\b|"
    r"you\s+(?:can|may|could)\s+(?:upload|provide|check|share|clarify|try|add|ask|refer)\b|"
    r"feel\s+free\s+to\b|"
    r"if\s+you\s+(?:would\s+like|want|have)\b)",
    re.IGNORECASE,
)


def _split_sentences(text: str) -> list[str]:
    """Split text into sentence-like segments with citation brackets removed."""
    cleaned = _ANY_REF_RE.sub("", text or "")
    return [part.strip() for part in _SENTENCE_SPLIT_RE.split(cleaned) if part.strip()]


def _is_abstention_text(text: str) -> bool:
    """Return True when a segment contains an abstention phrase."""
    lowered = text.lower()
    return any(phrase in lowered for phrase in _ABSTENTION_PHRASES)


def _is_followup_instruction(text: str) -> bool:
    """Return True for polite non-factual user guidance without numeric claims."""
    stripped = text.strip()
    return bool(
        stripped
        and not _factual_numbers(stripped)
        and _FOLLOWUP_INSTRUCTION_RE.match(stripped)
    )


def _split_abstention_clause(clause: str) -> list[str]:
    """Separate trailing factual clauses joined to an abstention via 'and' or comma splice."""
    parts = [clause]
    for match in _ABSTENTION_TAIL_SPLIT_RE.finditer(clause):
        left = clause[: match.start()].strip()
        right = clause[match.end() :].strip()
        if not left or not right or not _is_abstention_text(left):
            continue
        if _FACTUAL_VERB_RE.search(right) or _factual_numbers(right):
            parts = [left, *_split_abstention_clause(right)]
            break
    return parts


def _factual_clauses(text: str, *, skip_followup: bool = False) -> list[str]:
    """Return non-abstention clauses from sentence-split text."""
    clauses: list[str] = []
    for sentence in _split_sentences(text):
        if skip_followup and _is_followup_instruction(sentence):
            continue
        for clause in _CLAUSE_SPLIT_RE.split(sentence):
            stripped = clause.strip()
            if not stripped:
                continue
            if _is_abstention_text(stripped):
                for part in _split_abstention_clause(stripped):
                    if not _is_abstention_text(part):
                        clauses.append(part)
            else:
                clauses.append(stripped)
    return clauses


def _has_factual_claim(text: str) -> bool:
    """Return True when any non-abstention clause makes a substantive factual claim."""
    skip_followup = _is_abstention_text(text)
    return any(
        len(_content_terms(clause)) >= MIN_CLAIM_TERMS or bool(_factual_numbers(clause))
        for clause in _factual_clauses(text, skip_followup=skip_followup)
    )


def _content_terms(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9_]{3,}", text.lower())
    return {w[:5] if len(w) > 6 else w for w in words if w not in _STOPWORDS}


def _factual_numbers(text: str, verified_pages: set[str] | None = None) -> set[str]:
    """Extract factual numbers while ignoring list prefixes and verified prose page refs."""
    cleaned = re.sub(r"(?m)^\s*\d+[.)]\s+", "", text)
    if verified_pages:
        def _strip_verified_page(match: re.Match[str]) -> str:
            return "" if match.group(1) in verified_pages else match.group(0)

        cleaned = re.sub(r"\bpages?\s+(\d+)\b", _strip_verified_page, cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\bp\.?\s*(\d+)\b", _strip_verified_page, cleaned, flags=re.IGNORECASE)
    raw = re.findall(r"\b\d+(?:,\d{3})*(?:\.\d+)?\b", cleaned)
    return {n.replace(",", "") for n in raw}


def _build_chunk_lookup(retrieved_chunks: list[dict[str, Any]]) -> dict[str, Any]:
    """Index retrieved chunk texts and identifiers for fast citation resolution."""
    by_filename_page: dict[tuple[str, str], list[str]] = {}
    by_source_id_page: dict[tuple[str, str], list[str]] = {}
    by_note_id: dict[str, dict[str, Any]] = {}
    known_filenames: set[str] = set()
    known_source_ids: set[str] = set()

    for chunk in retrieved_chunks:
        text = chunk.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        meta = chunk.get("metadata") or {}
        content_type = meta.get("content_type", "source")

        if content_type == "note":
            note_id = meta.get("note_id")
            if note_id is not None and str(note_id).strip():
                nid = str(note_id).strip()
                entry = by_note_id.setdefault(nid, {"title": meta.get("title"), "texts": []})
                entry["texts"].append(text.strip())
        else:
            source_id = meta.get("source_id")
            filename = meta.get("filename")
            page = meta.get("page")
            page_str = str(page).strip() if page is not None else ""
            if source_id is not None and str(source_id).strip():
                sid = str(source_id).strip()
                known_source_ids.add(sid)
                if page_str:
                    by_source_id_page.setdefault((sid, page_str), []).append(text.strip())
            if filename is not None and str(filename).strip():
                fname = str(filename).strip()
                known_filenames.add(fname)
                if page_str:
                    by_filename_page.setdefault((fname, page_str), []).append(text.strip())

    return {
        "has_ledger": False,
        "by_ref": {},
        "dropped_refs": set(),
        "by_filename_page": by_filename_page,
        "filename_page_source_ids": {},
        "by_source_id_page": by_source_id_page,
        "by_note_id": by_note_id,
        "known_filenames": known_filenames,
        "known_source_ids": known_source_ids,
    }


def _build_ledger_lookup(ledger: EvidenceLedger) -> dict[str, Any]:
    """Index only chunks present in the request-scoped EvidenceLedger."""
    by_ref: dict[str, list[str]] = {}
    by_filename_page: dict[tuple[str, str], list[str]] = {}
    filename_page_source_ids: dict[tuple[str, str], set[str]] = {}
    by_source_id_page: dict[tuple[str, str], list[str]] = {}
    by_note_id: dict[str, dict[str, Any]] = {}
    known_filenames: set[str] = set()
    known_source_ids: set[str] = set()

    for chunk in ledger.chunks:
        text = chunk.text.strip()
        if not text:
            continue
        by_ref[chunk.ref] = [text]

        if chunk.content_type == "note":
            if chunk.note_id:
                entry = by_note_id.setdefault(chunk.note_id, {"title": chunk.title, "texts": []})
                entry["texts"].append(text)
            continue

        page_str = str(chunk.page).strip() if chunk.page is not None else ""
        if chunk.source_id:
            known_source_ids.add(chunk.source_id)
            if page_str:
                by_source_id_page.setdefault((chunk.source_id, page_str), []).append(text)
        if chunk.filename:
            known_filenames.add(chunk.filename)
            if page_str:
                key = (chunk.filename, page_str)
                by_filename_page.setdefault(key, []).append(text)
                source_identity = chunk.source_id or f"__missing__:{chunk.ref}"
                filename_page_source_ids.setdefault(key, set()).add(source_identity)

    return {
        "has_ledger": True,
        "by_ref": by_ref,
        "dropped_refs": set(ledger.dropped_refs),
        "by_filename_page": by_filename_page,
        "filename_page_source_ids": filename_page_source_ids,
        "by_source_id_page": by_source_id_page,
        "by_note_id": by_note_id,
        "known_filenames": known_filenames,
        "known_source_ids": known_source_ids,
    }


def _resolve_marker(
    match: re.Match[str],
    lookup: dict[str, Any],
) -> tuple[list[str] | None, str | None, str | None]:
    """Resolve a strict citation marker to (texts, failure_category, error_message)."""
    if match.group("chunk_ref") is not None:
        ref = match.group("chunk_ref").strip()
        if not lookup.get("has_ledger"):
            return None, "invalid_source_reference", f"Chunk reference '{ref}' requires an evidence ledger."
        if ref in lookup["dropped_refs"]:
            return None, "invalid_source_reference", f"Cited chunk reference '{ref}' was dropped from context."
        texts = lookup["by_ref"].get(ref)
        if texts is not None:
            return texts, None, None
        return None, "invalid_source_reference", f"Cited chunk reference '{ref}' was not found in context ledger."

    if match.group("filename") is not None:
        fname = match.group("filename").strip()
        page = match.group("src_page").strip()
        key = (fname, page)
        if lookup.get("has_ledger") and len(lookup["filename_page_source_ids"].get(key, set())) > 1:
            return (
                None,
                "mismatched_source",
                f"Ambiguous source reference '{fname}' (page {page}) matches multiple sources.",
            )
        texts = lookup["by_filename_page"].get(key)
        if texts is not None:
            return texts, None, None
        if fname in lookup["known_filenames"]:
            return None, "page_mismatch", f"Page mismatch for source '{fname}': page {page} was not retrieved."
        return None, "invalid_source_reference", f"Cited source '{fname}' (page {page}) was not retrieved."

    if match.group("source_id") is not None:
        sid = match.group("source_id").strip()
        page = match.group("id_page").strip()
        texts = lookup["by_source_id_page"].get((sid, page))
        if texts is not None:
            return texts, None, None
        if sid in lookup["known_source_ids"]:
            return None, "page_mismatch", f"Page mismatch for source_id={sid}: page {page} was not retrieved."
        return None, "invalid_source_reference", f"Cited source_id={sid} (page {page}) was not retrieved."

    nid = match.group("note_id").strip()
    cited_title = match.group("title").strip()
    note_entry = lookup["by_note_id"].get(nid)
    if note_entry is None:
        return None, "invalid_source_reference", f"Cited note_id={nid} was not retrieved."

    raw_expected_title = note_entry.get("title")
    expected_title = (
        raw_expected_title.strip() if isinstance(raw_expected_title, str) else ""
    ) or "Untitled note"
    if cited_title.lower() != expected_title.lower():
        return (
            None,
            "mismatched_source",
            f"Note title mismatch for note_id={nid}: cited '{cited_title}', expected '{expected_title}'.",
        )
    return note_entry["texts"], None, None


def _grounding_failure(
    claim_text: str,
    cited_text: str,
    cited_pages: set[str],
) -> str | None:
    """Return an error detail string if claim_text lacks numeric or lexical support."""
    missing_nums = _factual_numbers(claim_text, verified_pages=cited_pages) - _factual_numbers(
        cited_text
    )
    claim_terms = _content_terms(claim_text)
    detail_parts: list[str] = []
    if missing_nums:
        detail_parts.append(f"ungrounded numbers={sorted(missing_nums)}")
    if len(claim_terms) >= MIN_CLAIM_TERMS:
        cited_terms = _content_terms(cited_text)
        overlap = len(claim_terms & cited_terms) / len(claim_terms)
        if overlap < MIN_GROUNDING_OVERLAP:
            detail_parts.append(f"term_overlap={overlap:.2f}<{MIN_GROUNDING_OVERLAP}")
    if not detail_parts:
        return None
    return f"Cited claim lacks support in referenced chunk text ({', '.join(detail_parts)})."


def validate_inline_citations(
    answer_text: str,
    retrieved_chunks: list[dict[str, Any]],
    *,
    ledger: EvidenceLedger | None = None,
) -> dict[str, Any]:
    """Validate inline citations and claim grounding against ledger or retrieved chunks."""
    lookup = (
        _build_ledger_lookup(ledger)
        if ledger is not None
        else _build_chunk_lookup(retrieved_chunks)
    )
    has_retrieved_text = bool(
        lookup["by_ref"]
        or lookup["by_filename_page"]
        or lookup["by_source_id_page"]
        or lookup["by_note_id"]
    )
    is_abstention = _is_abstention_text(answer_text or "") and not _has_factual_claim(
        answer_text or ""
    )

    raw_refs = list(_ANY_REF_RE.finditer(answer_text or ""))
    errors: list[str] = []
    failure_categories: list[str] = []

    def add_failure(category: str, message: str) -> None:
        if category not in failure_categories:
            failure_categories.append(category)
        errors.append(message)

    if not raw_refs:
        if has_retrieved_text and not is_abstention:
            add_failure("missing_citations", "Answer has no inline citations despite non-empty context.")
        return {
            "is_valid": len(errors) == 0,
            "requires_citations": has_retrieved_text and not is_abstention,
            "is_abstention": is_abstention,
            "citation_count": 0,
            "valid_citation_count": 0,
            "failure_categories": failure_categories,
            "errors": errors,
        }

    # Resolve every bracketed reference (catching malformed syntax like [Source: Title | Note ID: id]).
    resolved_markers: list[tuple[re.Match[str], list[str] | None]] = []
    valid_citation_count = 0
    for ref_match in raw_refs:
        strict_match = _STRICT_MARKER_RE.fullmatch(ref_match.group(0))
        if strict_match is None:
            add_failure("invalid_source_reference", f"Malformed citation marker: {ref_match.group(0)}")
            resolved_markers.append((ref_match, None))
            continue

        texts, cat, err = _resolve_marker(strict_match, lookup)
        if cat is not None and err is not None:
            add_failure(cat, err)
            resolved_markers.append((ref_match, None))
        else:
            valid_citation_count += 1
            resolved_markers.append((ref_match, texts))

    # Group consecutive citation markers (e.g., stacked at end of sentence/paragraph) and check claim support.
    pos = 0
    idx = 0
    all_valid_cited_texts: list[str] = []
    all_valid_cited_pages: set[str] = set()
    while idx < len(resolved_markers):
        first_match, _ = resolved_markers[idx]
        raw_claim_text = (answer_text[pos:first_match.start()] or "").strip()
        group = [resolved_markers[idx]]
        nxt = idx + 1
        while nxt < len(resolved_markers):
            gap = answer_text[group[-1][0].end():resolved_markers[nxt][0].start()]
            if re.fullmatch(r"[\s,;.&]*(?:and\s+)?[\s,;.]*", gap or ""):
                group.append(resolved_markers[nxt])
                nxt += 1
            else:
                break
        pos = group[-1][0].end()
        idx = nxt

        cited_pages: set[str] = set()
        for m, texts in group:
            if texts is not None:
                all_valid_cited_texts.extend(texts)
            sm = _STRICT_MARKER_RE.fullmatch(m.group(0))
            if sm is not None:
                pg = (sm.group("src_page") or sm.group("id_page") or "").strip()
                if pg and texts is not None:
                    cited_pages.add(pg)
                    all_valid_cited_pages.add(pg)

        # Drop abstention clauses so missing-info remarks do not dilute factual claim grounding.
        claim_text = (
            "\n".join(_factual_clauses(raw_claim_text, skip_followup=True)).strip()
            if _is_abstention_text(raw_claim_text)
            else raw_claim_text
        )
        if not claim_text:
            continue

        # Only check claim grounding when all markers in the group resolved to valid retrieved texts.
        if any(texts is None for _, texts in group):
            continue

        cited_text = " ".join(t for _, texts in group if texts for t in texts)
        failure_detail = _grounding_failure(claim_text, cited_text, cited_pages)
        if failure_detail is not None:
            add_failure("unsupported_claim", failure_detail)

    # Also validate trailing factual claims after the final citation marker.
    trailing_raw = (answer_text[pos:] or "").lstrip(" \t\r\n.,;:")
    if trailing_raw and all_valid_cited_texts:
        trailing_claim = "\n".join(
            _factual_clauses(trailing_raw, skip_followup=True)
        ).strip()
        if trailing_claim:
            failure_detail = _grounding_failure(
                trailing_claim,
                " ".join(all_valid_cited_texts),
                all_valid_cited_pages,
            )
            if failure_detail is not None:
                add_failure("unsupported_claim", failure_detail)

    return {
        "is_valid": len(errors) == 0,
        "requires_citations": has_retrieved_text and not is_abstention,
        "is_abstention": is_abstention,
        "citation_count": len(raw_refs),
        "valid_citation_count": valid_citation_count,
        "failure_categories": failure_categories,
        "errors": errors,
    }
