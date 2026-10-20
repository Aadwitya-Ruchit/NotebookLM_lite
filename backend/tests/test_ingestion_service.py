
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.rag.document_processor import DocumentProcessingError
from app.services.ingestion_service import IngestionService


@pytest.fixture
def setup_ingestion(tmp_path, monkeypatch):
    user_id = uuid4()
    notebook_id = uuid4()
    source_id = uuid4()
    file_path = tmp_path / "source.pdf"
    file_path.write_bytes(b"%PDF-1.4 test")

    source = SimpleNamespace(
        id=source_id,
        user_id=user_id,
        notebook_id=notebook_id,
        file_type="pdf",
        file_path=str(file_path),
        status="PENDING",
        error_message=None,
    )

    db = Mock()
    service = IngestionService.__new__(IngestionService)
    service.document_processor = Mock()
    service.chunker = Mock()
    service.embedding_service = Mock()
    service.vector_store = Mock()

    monkeypatch.setattr(
        "app.services.ingestion_service.get_source_by_id",
        Mock(return_value=source),
    )

    return SimpleNamespace(
        service=service,
        db=db,
        source=source,
        user_id=user_id,
        notebook_id=notebook_id,
        source_id=source_id,
        file_path=file_path,
    )


def test_source_not_found_returns_404(setup_ingestion, monkeypatch):
    context = setup_ingestion

    monkeypatch.setattr(
        "app.services.ingestion_service.get_source_by_id",
        Mock(return_value=None),
    )

    with pytest.raises(HTTPException) as exc:
        context.service.prepare_chunks_from_source(
            context.db, context.source_id, context.user_id
        )

    assert exc.value.status_code == 404


def test_missing_file_returns_404(setup_ingestion):
    context = setup_ingestion
    context.file_path.unlink()

    with pytest.raises(HTTPException) as exc:
        context.service.prepare_chunks_from_source(
            context.db, context.source_id, context.user_id
        )

    assert exc.value.status_code == 404


def test_unsupported_source_type_returns_400(setup_ingestion):
    context = setup_ingestion
    context.source.file_type = "txt"

    with pytest.raises(HTTPException) as exc:
        context.service.prepare_chunks_from_source(
            context.db, context.source_id, context.user_id
        )

    assert exc.value.status_code == 400


def test_successful_processing_returns_chunks(setup_ingestion, monkeypatch):
    context = setup_ingestion
    expected_chunks = [
        Mock(page_content="This is sample PDF text.", metadata={"page": 1})
    ]
    context.service.embedding_service.embed_texts.return_value = [
        [0.1, 0.2, 0.3]
    ]

    monkeypatch.setattr(
        context.service.document_processor,
        "process",
        Mock(return_value=Mock()),
    )
    monkeypatch.setattr(
        context.service.chunker,
        "chunk_document",
        Mock(return_value=expected_chunks),
    )

    result = context.service.prepare_chunks_from_source(
        context.db, context.source_id, context.user_id
    )

    assert result == expected_chunks
    assert context.source.status == "COMPLETED"
    context.service.vector_store.ensure_collection.assert_called_once()
    context.service.vector_store.upsert_chunks.assert_called_once_with(
        vectors=[[0.1, 0.2, 0.3]],
        payloads=[
            {
                "text": "This is sample PDF text.",
                "page": 1,
            }
        ],
        user_id=context.source.user_id,
        notebook_id=context.source.notebook_id,
        source_id=context.source.id,
    )


def test_processing_failure_marks_source_failed(
    setup_ingestion, monkeypatch
):
    context = setup_ingestion

    monkeypatch.setattr(
        context.service.document_processor,
        "process",
        Mock(
            side_effect=DocumentProcessingError("Invalid PDF")
        ),
    )

    with pytest.raises(HTTPException) as exc:
        context.service.prepare_chunks_from_source(
            context.db, context.source_id, context.user_id
        )

    assert exc.value.status_code == 422
    assert context.source.status == "FAILED"
    context.service.vector_store.delete_source_chunks.assert_called_once_with(
        user_id=context.source.user_id,
        notebook_id=context.source.notebook_id,
        source_id=context.source.id,
    )
