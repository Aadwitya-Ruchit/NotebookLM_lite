
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.rag.vector_store import VectorStore
from app.repo.notebook_repo import NotebookRepository
from app.schemas.notebook import NotebookCreate, NotebookUpdate


class NotebookService:

    @staticmethod
    def list_notebooks(
        db: Session,
        user_id: UUID,
        skip: int = 0,
        limit: int = 100,
    ):
        return NotebookRepository.list_by_user(
            db=db,
            user_id=user_id,
            skip=skip,
            limit=limit,
        )

    @staticmethod
    def create_notebook(
        db: Session,
        user_id: UUID,
        notebook_in: NotebookCreate,
    ):
        return NotebookRepository.create(
            db=db,
            user_id=user_id,
            notebook_in=notebook_in,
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

    @staticmethod
    def update_notebook(
        db: Session,
        notebook_id: UUID,
        user_id: UUID,
        notebook_in: NotebookUpdate,
    ):
        notebook = NotebookService.get_notebook(
            db=db,
            notebook_id=notebook_id,
            user_id=user_id,
        )

        return NotebookRepository.update(
            db=db,
            notebook=notebook,
            notebook_in=notebook_in,
        )

    @staticmethod
    def delete_notebook(
        db: Session,
        notebook_id: UUID,
        user_id: UUID,
    ) -> None:
        notebook = NotebookService.get_notebook(
            db=db,
            notebook_id=notebook_id,
            user_id=user_id,
        )

        from app.services import source_service
        from app.services.storage import get_storage_backend

        storage = get_storage_backend(lambda: Path(source_service.UPLOAD_DIR))
        quarantined: list[tuple[str, str | None]] = []
        for source in notebook.sources:
            if source.file_path:
                token = storage.quarantine(source.file_path)
                if token is not None:
                    quarantined.append((source.file_path, token))

        try:
            vector_store = VectorStore(url=settings.QDRANT_URL)
            try:
                vector_store.delete_notebook_chunks(
                    user_id=user_id,
                    notebook_id=notebook_id,
                )
            finally:
                vector_store.close()

            NotebookRepository.delete(
                db=db,
                notebook=notebook,
            )
        except Exception:
            db.rollback()
            for stored_path, token in quarantined:
                storage.restore(stored_path, token)
            raise

        for stored_path, token in quarantined:
            storage.finalize_delete(stored_path, token)
