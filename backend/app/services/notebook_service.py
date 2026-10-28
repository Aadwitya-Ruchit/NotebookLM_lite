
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

        quarantined: list[tuple[Path, Path]] = []
        for source in notebook.sources:
            if source.file_path:
                file_path = Path(source.file_path)
                if file_path.exists():
                    quarantine_path = file_path.with_name(
                        f".{file_path.name}.deleting"
                    )
                    file_path.replace(quarantine_path)
                    quarantined.append((file_path, quarantine_path))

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
            for file_path, quarantine_path in quarantined:
                if (
                    quarantine_path.exists()
                    and not file_path.exists()
                ):
                    try:
                        quarantine_path.replace(file_path)
                    except OSError:
                        pass
            raise

        for _, quarantine_path in quarantined:
            try:
                quarantine_path.unlink(missing_ok=True)
            except OSError:
                pass
