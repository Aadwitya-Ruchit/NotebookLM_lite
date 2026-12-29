import pytest

from app.rag.context_builder import ContextBuilder


def test_build_context_includes_text_and_metadata():
    builder = ContextBuilder()

    chunks = [
        {
            "text": "Machine learning uses data to learn patterns.",
            "score": 0.95,
            "metadata": {"page": 3, "source_id": "source-123"},
        }
    ]

    context = builder.build_context(chunks)

    assert "Machine learning uses data to learn patterns." in context
    assert "Page: 3" in context
    assert "source-123" in context


def test_build_context_preserves_retrieval_order():
    builder = ContextBuilder()

    chunks = [
        {"text": "First relevant chunk.", "metadata": {"page": 1}},
        {"text": "Second relevant chunk.", "metadata": {"page": 2}},
    ]

    context = builder.build_context(chunks)

    assert context.index("First relevant chunk.") < context.index(
        "Second relevant chunk."
    )


def test_build_context_skips_empty_or_invalid_chunks():
    builder = ContextBuilder()

    chunks = [
        {"text": "", "metadata": {}},
        {"text": "   ", "metadata": {}},
        {"text": None, "metadata": {}},
        {"text": "Valid content.", "metadata": {}},
    ]

    context = builder.build_context(chunks)

    assert context == "[Source ID: Unknown | Page: Unknown]\nValid content."


def test_build_context_returns_empty_string_for_no_chunks():
    builder = ContextBuilder()

    assert builder.build_context([]) == ""


def test_max_tokens_must_be_positive():
    with pytest.raises(ValueError):
        ContextBuilder(max_tokens=0)


def test_context_respects_approximate_token_budget():
    builder = ContextBuilder(max_tokens=20)

    chunks = [
        {"text": "A" * 200, "metadata": {"page": 1}},
        {"text": "This second chunk should not appear.", "metadata": {"page": 2}},
    ]

    context = builder.build_context(chunks)

    assert "Second chunk should not appear" not in context
    assert len(context) <= 20 * 4


def test_build_context_formats_note_chunks():
    builder = ContextBuilder()

    chunks = [
        {
            "text": "Architecture discussion notes.",
            "score": 0.92,
            "metadata": {
                "content_type": "note",
                "title": "Architecture Plan",
                "note_id": "note-456",
            },
        }
    ]

    context = builder.build_context(chunks)

    assert "[Note: Architecture Plan | Note ID: note-456]" in context
    assert "Architecture discussion notes." in context


def test_build_context_with_ledger_assigns_refs_and_skips_empty_chunks():
    builder = ContextBuilder()
    chunks = [
        {"text": "", "metadata": {"source_id": "skip-1", "page": 1}},
        {"text": "   \n\t  ", "metadata": {"source_id": "skip-2", "page": 1}},
        {"text": None, "metadata": {"source_id": "skip-3", "page": 1}},
        {"text": 123, "metadata": {"source_id": "skip-4", "page": 1}},
        {
            "text": "First valid chunk.",
            "metadata": {
                "source_id": "src-1",
                "filename": "doc.pdf",
                "page": 2,
                "chunk_index": 0,
            },
        },
        {
            "text": "Second valid note.",
            "metadata": {"content_type": "note", "note_id": "note-1", "title": "Plan"},
        },
        {"text": "Missing metadata chunk.", "metadata": {}},
    ]

    context, ledger = builder.build_context_with_ledger(chunks)

    assert context == builder.build_context(chunks)
    assert [c.ref for c in ledger.chunks] == ["C1", "C2", "C3"]
    assert ledger.truncated_refs == ()
    assert ledger.dropped_refs == ()

    c1, c2, c3 = ledger.chunks
    assert (c1.content_type, c1.source_id, c1.note_id, c1.filename, c1.page, c1.chunk_index) == (
        "source", "src-1", None, "doc.pdf", 2, 0
    )
    assert (c2.content_type, c2.source_id, c2.note_id, c2.title, c2.page, c2.chunk_index) == (
        "note", None, "note-1", "Plan", None, None
    )
    assert (c3.source_id, c3.filename, c3.page, c3.chunk_index) == (None, None, None, None)


def test_evidence_span_offsets_match_raw_included_text():
    from app.rag.evidence_ledger import extract_evidence_spans

    raw = "  Header line\n\n- Bullet one  \n  - Bullet two\nLast line"
    spans = extract_evidence_spans(raw)

    assert [s.text for s in spans] == [
        "Header line",
        "- Bullet one",
        "- Bullet two",
        "Last line",
    ]
    for span in spans:
        assert raw[span.start:span.end] == span.text


def test_build_context_with_ledger_tracks_line_safe_truncation_and_dropped_refs(caplog):
    import json
    import logging

    builder = ContextBuilder(max_tokens=30)
    chunks = [
        {
            "text": "Line one stays.\nLine two stays.\nLine three is far too long to fit inside the budget here.",
            "metadata": {"source_id": "s1", "filename": "secret_doc.pdf", "page": 1, "chunk_index": 0},
        },
        {
            "text": "Dropped secret content 9876.",
            "metadata": {"source_id": "s2", "filename": "other.pdf", "page": 2, "chunk_index": 1},
        },
        {
            "text": "   ",
            "metadata": {"source_id": "s3", "page": 3},
        },
    ]

    with caplog.at_level(logging.INFO):
        context, ledger = builder.build_context_with_ledger(chunks)

    assert [c.ref for c in ledger.chunks] == ["C1"]
    assert ledger.chunks[0].truncated is True
    assert ledger.truncated_refs == ("C1",)
    assert ledger.dropped_refs == ("C2",)
    # Truncation prefers a line boundary and never keeps unseen tail text in the ledger.
    assert "Line one stays." in ledger.chunks[0].text
    assert "Line three" not in ledger.chunks[0].text
    assert "Line three" not in context
    assert "Dropped secret content" not in context
    for span in ledger.chunks[0].spans:
        assert ledger.chunks[0].text[span.start:span.end] == span.text

    events = [json.loads(r.message) for r in caplog.records if r.name == "app.rag.context_builder"]
    assert len(events) == 1
    assert events[0]["evidence_chunk_count"] == 1
    assert events[0]["evidence_truncated_count"] == 1
    assert events[0]["evidence_dropped_count"] == 1
    raw_event = json.dumps(events[0])
    assert "secret_doc.pdf" not in raw_event
    assert "Dropped secret content" not in raw_event


def test_build_context_with_ledger_records_all_overflow_chunks_as_dropped():
    builder = ContextBuilder(max_tokens=15)
    chunks = [
        {"text": "Alpha fits.", "metadata": {"source_id": "s1", "page": 1}},
        {"text": "Beta overflows completely because header plus text exceeds budget.", "metadata": {"source_id": "s2", "page": 2}},
        {"text": "Gamma also dropped.", "metadata": {"source_id": "s3", "page": 3}},
    ]

    _, ledger = builder.build_context_with_ledger(chunks)

    assert [c.ref for c in ledger.chunks] == ["C1"]
    assert ledger.truncated_refs == ()
    assert ledger.dropped_refs == ("C2", "C3")
