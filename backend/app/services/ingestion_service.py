
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.source import Source
from app.repo.source_repo import get_source_by_id
from app.rag.document_processor import (
    DocumentProcessor,
    DocumentProcessingError,
)
from app.rag.chunker import DocumentChunker
from app.rag.embedding_service import EmbeddingService
from app.rag.vector_store import VectorStore
from app.core.config import settings


class IngestionService:
    """Prepare an owned PDF source for embedding and vector storage."""

    def __init__(self) -> None:
        self.document_processor = DocumentProcessor()
        self.chunker = DocumentChunker()
        self.embedding_service = EmbeddingService()
        self.vector_store = VectorStore(url=settings.QDRANT_URL)

    
    def prepare_chunks_from_source(
        self,
        db: Session,
        source_id: UUID,
        user_id: UUID,
    ):
        source = get_source_by_id(
            db=db,
            source_id=source_id,
            user_id=user_id,
        )

        if source is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Source not found",
            )

        if source.file_type.lower() != "pdf":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unsupported source type",
            )

        file_path = Path(source.file_path)

        if not file_path.is_file():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Source file not found",
            )

        try:
            source.status = "PROCESSING"
            source.error_message = None
            db.commit()

            extracted_document = self.document_processor.process(file_path)

            chunks = self.chunker.chunk_document(
                extracted_document,
                user_id=source.user_id,
                notebook_id=source.notebook_id,
                source_id=source.id,
            )

            if not chunks:
                raise DocumentProcessingError(
                    "The PDF produced no usable text chunks."
                )

            texts = [chunk.page_content for chunk in chunks]
            vectors = self.embedding_service.embed_texts(texts)

            payloads = [
                {
                    "text": chunk.page_content,
                    **chunk.metadata,
                }
                for chunk in chunks
            ]

            self.vector_store.ensure_collection()

            self.vector_store.upsert_chunks(
                vectors=vectors,
                payloads=payloads,
                user_id=source.user_id,
                notebook_id=source.notebook_id,
                source_id=source.id,
            )

            source.status = "PROCESSED"
            source.error_message = None
            db.commit()

            return chunks

        except DocumentProcessingError as exc:
            db.rollback()

            current_source = get_source_by_id(
                db=db,
                source_id=source_id,
                user_id=user_id,
            )

            if current_source is not None:
                current_source.status = "FAILED"
                current_source.error_message = str(exc)
                db.commit()

            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="The PDF could not be processed.",
            ) from exc

        except Exception as exc:
            db.rollback()

            # Remove any partially stored vectors for this source.
            try:
                self.vector_store.delete_source_chunks(
                    user_id=source.user_id,
                    notebook_id=source.notebook_id,
                    source_id=source.id,
                )
            except Exception:
                pass

            current_source = get_source_by_id(
                db=db,
                source_id=source_id,
                user_id=user_id,
            )

            if current_source is not None:
                current_source.status = "FAILED"
                current_source.error_message = (
                    f"Ingestion failed: {type(exc).__name__}"
                )
                db.commit()

            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Source ingestion failed.",
            ) from exc