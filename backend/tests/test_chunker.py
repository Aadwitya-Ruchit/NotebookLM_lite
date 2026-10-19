
from uuid import uuid4

import pytest

from app.rag.chunker import DocumentChunker
from app.rag.document_processor import ExtractedDocument, ExtractedPage


@pytest.fixture
def ids():
    return {
        "user_id": uuid4(),
        "notebook_id": uuid4(),
        "source_id": uuid4(),
    }


def test_empty_pages_produce_no_chunks(ids):
    document = ExtractedDocument(
        pages=[ExtractedPage(page_number=1, text="   ")],
        page_count=1,
    )

    chunks = DocumentChunker().chunk_document(document, **ids)

    assert chunks == []


def test_chunks_preserve_required_metadata(ids):
    document = ExtractedDocument(
        pages=[ExtractedPage(page_number=3, text="Useful content " * 100)],
        page_count=3,
    )

    chunks = DocumentChunker(chunk_size=100, chunk_overlap=20).chunk_document(
        document, **ids
    )

    assert len(chunks) > 1

    for index, chunk in enumerate(chunks):
        assert chunk.metadata == {
            "user_id": str(ids["user_id"]),
            "notebook_id": str(ids["notebook_id"]),
            "source_id": str(ids["source_id"]),
            "source_type": "pdf",
            "page": 3,
            "chunk_index": index,
        }
        assert len(chunk.page_content) <= 100


def test_chunks_preserve_page_numbers_and_do_not_cross_pages(ids):
    document = ExtractedDocument(
        pages=[
            ExtractedPage(page_number=1, text="FIRST_PAGE " * 15),
            ExtractedPage(page_number=2, text="SECOND_PAGE " * 15),
        ],
        page_count=2,
    )

    chunks = DocumentChunker(chunk_size=50, chunk_overlap=10).chunk_document(
        document, **ids
    )

    assert chunks
    assert all(
        chunk.metadata["page"] == 1
        for chunk in chunks
        if "FIRST_PAGE" in chunk.page_content
    )
    assert all(
        chunk.metadata["page"] == 2
        for chunk in chunks
        if "SECOND_PAGE" in chunk.page_content
    )
    assert all(
        not ("FIRST_PAGE" in chunk.page_content and "SECOND_PAGE" in chunk.page_content)
        for chunk in chunks
    )


@pytest.mark.parametrize(
    ("chunk_size", "chunk_overlap"),
    [(0, 0), (100, 100), (100, 101), (100, -1)],
)
def test_rejects_invalid_chunk_configuration(chunk_size, chunk_overlap):
    with pytest.raises(ValueError):
        DocumentChunker(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
def test_consecutive_chunks_respect_configured_overlap(ids):
    text = " ".join(f"word{i}" for i in range(100))
    document = ExtractedDocument(
        pages=[ExtractedPage(page_number=1, text=text)],
        page_count=1,
    )

    chunk_size = 100
    chunk_overlap = 20

    chunks = DocumentChunker(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    ).chunk_document(document, **ids)

    assert len(chunks) > 1

    for previous, current in zip(chunks, chunks[1:]):
        assert len(previous.page_content) <= chunk_size
        assert len(current.page_content) <= chunk_size

        overlap = max(
            (
                size
                for size in range(
                    1, min(len(previous.page_content), len(current.page_content)) + 1
                )
                if previous.page_content.endswith(current.page_content[:size])
            ),
            default=0,
        )

        assert 0 < overlap <= chunk_overlap
    text = " ".join(f"word{i}" for i in range(100))
    document = ExtractedDocument(
        pages=[ExtractedPage(page_number=1, text=text)],
        page_count=1,
    )

    chunk_size = 100
    chunk_overlap = 20

    chunks = DocumentChunker(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    ).chunk_document(document, **ids)

    assert len(chunks) > 1

    for previous, current in zip(chunks, chunks[1:]):
        assert len(previous.page_content) <= chunk_size
        assert len(current.page_content) <= chunk_size

        # The chunks should share some trailing/leading content.
        previous_words = previous.page_content.split()
        current_words = current.page_content.split()

        overlap_size = min(len(previous_words), len(current_words))
        assert any(
            previous_words[-size:] == current_words[:size]
            for size in range(1, overlap_size + 1)
        )