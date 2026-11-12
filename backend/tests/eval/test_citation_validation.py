"""Deterministic tests for citation metadata validation."""

from unittest.mock import Mock
from uuid import uuid4

from app.schemas.chat import SourceReference
from app.services.chat_service import ChatService
from tests.eval.citation_validator import (
    INLINE_CITATION_VALIDATION_SUPPORTED,
    validate_citations,
)


def _sample_retrieved_chunks():
    return [
        {
            "text": "NovaTree uses a two-tier LSM-tree layout.",
            "score": 0.91,
            "metadata": {
                "content_type": "source",
                "source_id": "src-pdf-1",
                "filename": "nebuladb_architecture.pdf",
                "page": 1,
                "chunk_index": 0,
            },
        },
        {
            "text": "Minimum production cluster size is 5 nodes.",
            "score": 0.87,
            "metadata": {
                "content_type": "note",
                "note_id": "note-deploy-1",
                "title": "Cluster Deployment",
                "chunk_index": 0,
            },
        },
    ]


def test_valid_pdf_citation():
    retrieved = _sample_retrieved_chunks()
    citations = [
        SourceReference(
            type="source",
            source_id="src-pdf-1",
            filename="nebuladb_architecture.pdf",
            page=1,
            score=0.91,
        )
    ]

    result = validate_citations(citations, retrieved)

    assert result["is_valid"] is True
    assert result["valid_count"] == 1
    assert result["invalid_count"] == 0
    assert result["duplicate_count"] == 0
    assert result["inline_validation_supported"] is False


def test_valid_note_citation():
    retrieved = _sample_retrieved_chunks()
    citations = [
        {
            "type": "note",
            "note_id": "note-deploy-1",
            "title": "Cluster Deployment",
            "score": 0.87,
        }
    ]

    result = validate_citations(citations, retrieved)

    assert result["is_valid"] is True
    assert result["valid_count"] == 1
    assert result["invalid_count"] == 0


def test_wrong_source_id_rejected():
    retrieved = _sample_retrieved_chunks()
    citations = [
        SourceReference(
            type="source",
            source_id="src-wrong-999",
            filename="nebuladb_architecture.pdf",
            page=1,
        )
    ]

    result = validate_citations(citations, retrieved)

    assert result["is_valid"] is False
    assert result["valid_count"] == 0
    assert result["invalid_count"] == 1
    assert "not in retrieved chunks" in result["errors"][0]


def test_wrong_page_number_rejected():
    retrieved = _sample_retrieved_chunks()
    citations = [
        SourceReference(
            type="source",
            source_id="src-pdf-1",
            filename="nebuladb_architecture.pdf",
            page=99,
        )
    ]

    result = validate_citations(citations, retrieved)

    assert result["is_valid"] is False
    assert result["invalid_count"] == 1
    assert "Page mismatch" in result["errors"][0]


def test_invalid_note_id_rejected():
    retrieved = _sample_retrieved_chunks()
    citations = [
        SourceReference(
            type="note",
            note_id="note-nonexistent",
            title="Cluster Deployment",
        )
    ]

    result = validate_citations(citations, retrieved)

    assert result["is_valid"] is False
    assert result["invalid_count"] == 1
    assert "not in retrieved chunks" in result["errors"][0]


def test_citation_referring_to_non_retrieved_chunk_rejected():
    """Empty retrieval means any returned citation is ungrounded."""
    citations = [
        SourceReference(
            type="source",
            source_id="src-pdf-1",
            page=1,
        )
    ]

    result = validate_citations(citations, retrieved_chunks=[])

    assert result["is_valid"] is False
    assert result["invalid_count"] == 1


def test_missing_citation_identifiers_rejected():
    retrieved = _sample_retrieved_chunks()
    citations = [
        SourceReference(type="source", source_id=None, page=1),
        SourceReference(type="source", source_id="src-pdf-1", page=None),
        SourceReference(type="note", note_id=""),
        SourceReference(type="unknown", source_id="src-pdf-1"),
    ]

    result = validate_citations(citations, retrieved)

    assert result["is_valid"] is False
    assert result["valid_count"] == 0
    assert result["invalid_count"] == 4


def test_duplicate_citation_behavior():
    retrieved = _sample_retrieved_chunks()
    duplicate_citations = [
        SourceReference(type="source", source_id="src-pdf-1", page=1),
        SourceReference(type="source", source_id="src-pdf-1", page=1),
        SourceReference(type="note", note_id="note-deploy-1"),
        SourceReference(type="note", note_id="note-deploy-1"),
    ]

    strict_result = validate_citations(
        duplicate_citations, retrieved, allow_duplicates=False
    )
    assert strict_result["is_valid"] is False
    assert strict_result["valid_count"] == 2
    assert strict_result["duplicate_count"] == 2
    assert strict_result["invalid_count"] == 2

    dedup_result = validate_citations(
        duplicate_citations, retrieved, allow_duplicates=True
    )
    assert dedup_result["is_valid"] is True
    assert dedup_result["valid_count"] == 2
    assert dedup_result["duplicate_count"] == 2
    assert dedup_result["invalid_count"] == 0


def test_chat_service_generated_citations_pass_validation():
    """Citations produced by ChatService.answer() must match retrieved chunks and deduplicate."""
    retrieved = _sample_retrieved_chunks() + [
        {
            "text": "Additional text from page 1 of same PDF.",
            "score": 0.85,
            "metadata": {
                "content_type": "source",
                "source_id": "src-pdf-1",
                "filename": "nebuladb_architecture.pdf",
                "page": 1,
                "chunk_index": 1,
            },
        }
    ]

    retriever = Mock()
    retriever.retrieve.return_value = retrieved

    llm_provider = Mock()
    llm_provider.generate.return_value = "NovaTree uses an LSM-tree and 5 nodes."

    service = ChatService(retriever=retriever, llm_provider=llm_provider)
    response = service.answer(
        question="How does NovaTree work?",
        user_id=uuid4(),
        notebook_id=uuid4(),
    )

    validation = validate_citations(response["sources"], retrieved)
    assert validation["is_valid"] is True
    assert validation["valid_count"] == 2
    assert validation["duplicate_count"] == 0
    assert INLINE_CITATION_VALIDATION_SUPPORTED is False
