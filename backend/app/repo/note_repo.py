from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.note import Note


class NoteRepository:

    @staticmethod
    def get_by_id_and_user(
        db: Session,
        note_id: UUID,
        user_id: UUID,
    ) -> Note | None:
        statement = select(Note).where(
            Note.id == note_id,
            Note.user_id == user_id,
        )
        return db.scalar(statement)

    @staticmethod
    def list_by_notebook(
        db: Session,
        notebook_id: UUID,
        user_id: UUID,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Note]:
        statement = (
            select(Note)
            .where(
                Note.notebook_id == notebook_id,
                Note.user_id == user_id,
            )
            .order_by(Note.created_at.desc(), Note.id.desc())
            .offset(skip)
            .limit(limit)
        )
        return list(db.scalars(statement).all())

    @staticmethod
    def create(
        db: Session,
        notebook_id: UUID,
        user_id: UUID,
        title: str,
        content: str,
    ) -> Note:
        note = Note(
            notebook_id=notebook_id,
            user_id=user_id,
            title=title,
            content=content,
        )

        db.add(note)
        db.commit()
        db.refresh(note)

        return note

    @staticmethod
    def update(
        db: Session,
        note: Note,
        title: str | None = None,
        content: str | None = None,
    ) -> Note:
        if title is not None:
            note.title = title

        if content is not None:
            note.content = content

        db.commit()
        db.refresh(note)

        return note

    @staticmethod
    def delete(
        db: Session,
        note: Note,
    ) -> None:
        db.delete(note)
        db.commit()