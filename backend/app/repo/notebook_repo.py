
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.notebooks import Notebook
from app.schemas.notebook import NotebookCreate, NotebookUpdate


class NotebookRepository:

    @staticmethod
    def get_by_id_and_user(
        db: Session,
        notebook_id: UUID,
        user_id: UUID,
    ) -> Notebook | None:
        statement = select(Notebook).where(
            Notebook.id == notebook_id,
            Notebook.user_id == user_id,
        )
        return db.scalar(statement)

    @staticmethod
    def list_by_user(
        db: Session,
        user_id: UUID,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Notebook]:
        statement = (
            select(Notebook)
            .where(Notebook.user_id == user_id)
            .offset(skip)
            .limit(limit)
            .order_by(Notebook.created_at.desc())
        )
        return list(db.scalars(statement).all())

    @staticmethod
    def create(
        db: Session,
        user_id: UUID,
        notebook_in: NotebookCreate,
    ) -> Notebook:
        notebook = Notebook(
            user_id=user_id,
            title=notebook_in.title,
            description=notebook_in.description,
        )
        db.add(notebook)
        db.commit()
        db.refresh(notebook)
        return notebook

    @staticmethod
    def update(
        db: Session,
        notebook: Notebook,
        notebook_in: NotebookUpdate,
    ) -> Notebook:
        update_data = notebook_in.model_dump(exclude_unset=True)

        for field, value in update_data.items():
            setattr(notebook, field, value)

        db.commit()
        db.refresh(notebook)
        return notebook

    @staticmethod
    def delete(db: Session, notebook: Notebook) -> None:
        db.delete(notebook)
        db.commit()
