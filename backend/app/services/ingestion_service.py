
import logging
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.rag.chunker import DocumentChunker
from app.rag.document_processor import (
    DocumentProcessingError,
    DocumentProcessor,
)
from app.rag.embedding_service import EmbeddingService, get_embedding_service
from app.rag.vector_store import VectorStore
from app.repo.source_repo import get_source_by_id
from app.services import source_service
from app.services.storage import StorageBackend, get_storage_backend

logger = logging.getLogger(__name__)


class IngestionService:
    """Extract, chunk, embed, and index an owned PDF source."""

    def __init__(
        self,
        document_processor: DocumentProcessor | None = None,
        chunker: DocumentChunker | None = None,
        embedding_service: EmbeddingService | None = None,
        vector_store: VectorStore | None = None,
        storage: StorageBackend | None = None,
    ) -> None:
        self.document_processor = document_processor or DocumentProcessor()
        self.chunker = chunker or DocumentChunker()
        self.embedding_service = embedding_service or get_embedding_service()
        self.vector_store = vector_store or VectorStore(url=settings.QDRANT_URL)
        self.storage = storage or get_storage_backend(lambda: Path(source_service.UPLOAD_DIR))

    def prepare_chunks_from_source(
        self,
        db: Session,
        source_id: UUID,
        user_id: UUID,
        allow_processing: bool = False,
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

        storage = getattr(self, "storage", None) or get_storage_backend(
            lambda: Path(source_service.UPLOAD_DIR)
        )
        if not storage.exists(source.file_path):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Source file not found",
            )

        if source.status == "COMPLETED" and allow_processing:
            return []

        if source.status == "PROCESSING" and not allow_processing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Source ingestion is already in progress",
            )

        previous_status = source.status

        try:
            source.status = "PROCESSING"
            source.error_message = None
            db.commit()

            with storage.open_local_path(source.file_path) as local_path:
                extracted_document = self.document_processor.process(local_path)

            chunks = self.chunker.chunk_document(
                extracted_document,
                user_id=source.user_id,
                notebook_id=source.notebook_id,
                source_id=source.id,
                filename=getattr(source, "filename", None),
            )

            if not chunks:
                raise DocumentProcessingError(
                    "The PDF produced no usable text chunks."
                )

            texts = [chunk.page_content for chunk in chunks]
            vectors = self.embedding_service.embed_texts(texts)

            if len(vectors) != len(chunks):
                raise ValueError(
                    "Embedding count does not match chunk count."
                )

            payloads = [
                {
                    "text": chunk.page_content,
                    **chunk.metadata,
                }
                for chunk in chunks
            ]

            self.vector_store.ensure_collection()

            # Always delete existing source vectors before upserting so retries cannot duplicate chunks.
            self.vector_store.delete_source_chunks(
                user_id=source.user_id,
                notebook_id=source.notebook_id,
                source_id=source.id,
            )

            self.vector_store.upsert_chunks(
                vectors=vectors,
                payloads=payloads,
                user_id=source.user_id,
                notebook_id=source.notebook_id,
                source_id=source.id,
            )

            source.status = "COMPLETED"
            source.error_message = None
            db.commit()

            logger.info(
                "Ingestion completed for source_id=%s",
                source_id,
            )
            return chunks

        except Exception as exc:
            db.rollback()

            # Remove vectors if any part of ingestion failed.
            try:
                self.vector_store.delete_source_chunks(
                    user_id=source.user_id,
                    notebook_id=source.notebook_id,
                    source_id=source.id,
                )
            except Exception:
                logger.exception(
                    "Vector cleanup failed for source_id=%s",
                    source_id,
                )

            # Restore a usable DB session and persist the failure state.
            try:
                current_source = get_source_by_id(
                    db=db,
                    source_id=source_id,
                    user_id=user_id,
                )

                if current_source is not None:
                    current_source.status = "FAILED"
                    if isinstance(exc, DocumentProcessingError):
                        current_source.error_message = str(exc)
                    else:
                        current_source.error_message = (
                            f"Ingestion failed: {type(exc).__name__}"
                        )
                    db.commit()
            except Exception:
                db.rollback()
                logger.exception(
                    "Could not persist ingestion failure for source_id=%s",
                    source_id,
                )

            if isinstance(exc, DocumentProcessingError):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="The PDF could not be processed.",
                ) from exc

            if isinstance(exc, HTTPException):
                raise exc

            logger.exception(
                "Ingestion failed for source_id=%s",
                source_id,
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Source ingestion failed.",
            ) from exc