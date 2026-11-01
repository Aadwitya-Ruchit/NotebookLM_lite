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
