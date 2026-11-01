"""Manage notebook notes and their Qdrant vector indexes."""

import logging
from functools import lru_cache
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.repo.note_repo import NoteRepository
from app.repo.notebook_repo import NotebookRepository
from app.schemas.note import NoteCreate, NoteUpdate
from app.rag.embedding_service import EmbeddingService
from app.rag.vector_store import VectorStore
from app.core.config import settings

logger = logging.getLogger(__name__)

NOTE_SPLITTER = RecursiveCharacterTextSplitter(
    chunk_size=800,
    chunk_overlap=150,
    separators=["\n\n", "\n", " ", ""],
)


@lru_cache(maxsize=1)
def get_embedding_service() -> EmbeddingService:
    """Load the embedding model once instead of once per note operation."""
    return EmbeddingService()


class NoteService:
    """Manage notes and keep their vector indexes synchronized."""

    @staticmethod
    def _index_note(note) -> None:
        """Create searchable vectors for a note."""
        text = f"Title: {note.title}\n\n{note.content}".strip()
        chunks = NOTE_SPLITTER.split_text(text)

        if not chunks:
            raise ValueError("Cannot index an empty note.")

        embedding_service = get_embedding_service()
        vectors = embedding_service.embed_texts(chunks)

        vector_store = VectorStore(url=settings.QDRANT_URL)

        try:
            vector_store.ensure_collection()
            vector_store.upsert_chunks(
                vectors=vectors,
                payloads=[
                    {
                        "text": chunk,
                        "title": note.title,
                        "chunk_index": index,
                    }
                    for index, chunk in enumerate(chunks)
                ],
                user_id=note.user_id,
                notebook_id=note.notebook_id,
                note_id=note.id,
                content_type="note",
            )
        finally:
            vector_store.close()

    @staticmethod
    def _delete_note_vectors(note) -> None:
        """Delete vectors belonging to this specific note."""
        vector_store = VectorStore(url=settings.QDRANT_URL)

        try:
            vector_store.delete_note_chunks(
                user_id=note.user_id,
                notebook_id=note.notebook_id,
                note_id=note.id,
            )
        finally:
            vector_store.close()

    @staticmethod
    def list_notes(
        db: Session,
        notebook_id: UUID,
        user_id: UUID,
    ):
        NoteService.get_notebook(
            db=db,
            notebook_id=notebook_id,
            user_id=user_id,
        )

        return NoteRepository.list_by_notebook(
            db=db,
            notebook_id=notebook_id,
            user_id=user_id,
        )

    @staticmethod
    def create_note(
        db: Session,
        notebook_id: UUID,
        user_id: UUID,
        note_in: NoteCreate,
    ):
        NoteService.get_notebook(
            db=db,
            notebook_id=notebook_id,
            user_id=user_id,
        )

        note = NoteRepository.create(
            db=db,
            notebook_id=notebook_id,
            user_id=user_id,
            title=note_in.title,
            content=note_in.content,
        )

        try:
            NoteService._index_note(note)
        except Exception as exc:
            logger.exception("Failed to index newly created note %s", note.id)

            # Best-effort cleanup: avoid leaving a database note that
            # the service could not index.
            try:
                NoteService._delete_note_vectors(note)
            except Exception:
                logger.exception("Failed to clean up vectors for note %s", note.id)

            try:
                NoteRepository.delete(db=db, note=note)
            except Exception:
                logger.exception("Failed to clean up database note %s", note.id)

            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Note could not be indexed. Please try again.",
            ) from exc

        return note

    @staticmethod
    def get_note(
        db: Session,
        note_id: UUID,
        user_id: UUID,
        notebook_id: UUID | None = None,
    ):
        note = NoteRepository.get_by_id_and_user(
            db=db,
            note_id=note_id,
            user_id=user_id,
        )

        if note is None or (notebook_id is not None and note.notebook_id != notebook_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Note not found",
            )

        return note

    @staticmethod
    def update_note(
        db: Session,
        note_id: UUID,
        user_id: UUID,
        note_in: NoteUpdate,
        notebook_id: UUID | None = None,
    ):
        note = NoteService.get_note(
            db=db,
            note_id=note_id,
            user_id=user_id,
            notebook_id=notebook_id,
        )

        update_data = note_in.model_dump(exclude_unset=True)

        if not update_data:
            return note

        old_title = note.title
        old_content = note.content

        updated_note = NoteRepository.update(
            db=db,
            note=note,
            **update_data,
        )

        try:
            # Remove old vectors before adding the updated content.
            NoteService._delete_note_vectors(updated_note)
            NoteService._index_note(updated_note)
        except Exception as exc:
            logger.exception("Failed to reindex updated note %s", note_id)

            # Restore the previous database content.
            try:
                restored_note = NoteRepository.update(
                    db=db,
                    note=updated_note,
                    title=old_title,
                    content=old_content,
                )

                # Best-effort restoration of the previous index.
                NoteService._delete_note_vectors(restored_note)
                NoteService._index_note(restored_note)
            except Exception:
                logger.exception(
                    "Failed to restore note %s after indexing failure",
                    note_id,
                )

            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Note indexing failed. The previous version was restored where possible.",
            ) from exc

        return updated_note

    @staticmethod
    def delete_note(
        db: Session,
        note_id: UUID,
        user_id: UUID,
        notebook_id: UUID | None = None,
    ) -> None:
        note = NoteService.get_note(
            db=db,
            note_id=note_id,
            user_id=user_id,
            notebook_id=notebook_id,
        )

        try:
            # Delete vectors first. If Qdrant fails, retain the DB note.
            NoteService._delete_note_vectors(note)
        except Exception as exc:
            logger.exception("Failed to delete vectors for note %s", note_id)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Note could not be deleted because its index cleanup failed.",
            ) from exc

        NoteRepository.delete(
            db=db,
            note=note,
        )

    @staticmethod
    def get_notebook(
        db: Session,
        notebook_id: UUID,
        user_id: UUID,
    ):
        notebook = NotebookRepository.get_by_id_and_user(
            db=db,
            notebook_id=notebook_id,
            user_id=user_id,
        )

        if notebook is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Notebook not found",
            )

        return notebook
