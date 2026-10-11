from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.source import Source


def create_source(db: Session, source: Source) -> Source:
    db.add(source)
    db.commit()
    db.refresh(source)
    return source


def get_source_by_id(
    db: Session,
    source_id: UUID,
    user_id: UUID,
) -> Source | None:
    statement = select(Source).where(
        Source.id == source_id,
        Source.user_id == user_id,
    )
    return db.scalar(statement)


def get_sources_by_notebook(
    db: Session,
    notebook_id: UUID,
    user_id: UUID,
) -> list[Source]:
    statement = (
        select(Source)
        .where(
            Source.notebook_id == notebook_id,
            Source.user_id == user_id,
        )
        .order_by(Source.created_at.desc())
    )
    return list(db.scalars(statement).all())


def delete_source(db: Session, source: Source) -> None:
    db.delete(source)
    db.commit()
