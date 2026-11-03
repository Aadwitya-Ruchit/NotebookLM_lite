from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation


class ConversationRepository:

    @staticmethod
    def get_by_id_and_user(
        db: Session,
        conversation_id: UUID,
        user_id: UUID,
    ) -> Conversation | None:
        statement = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
        return db.scalar(statement)

    @staticmethod
    def list_by_notebook(
        db: Session,
        notebook_id: UUID,
        user_id: UUID,
    ) -> list[Conversation]:
        statement = (
            select(Conversation)
            .where(
                Conversation.notebook_id == notebook_id,
                Conversation.user_id == user_id,
            )
            .order_by(Conversation.updated_at.desc())
        )
        return list(db.scalars(statement).all())

    @staticmethod
    def create(
        db: Session,
        notebook_id: UUID,
        user_id: UUID,
        title: str | None = None,
        commit: bool = True,
    ) -> Conversation:
        conversation = Conversation(
            notebook_id=notebook_id,
            user_id=user_id,
            title=title,
        )

        db.add(conversation)
        if commit:
            db.commit()
            db.refresh(conversation)
        else:
            db.flush()

        return conversation

    @staticmethod
    def delete(
        db: Session,
        conversation: Conversation,
    ) -> None:
        db.delete(conversation)
        db.commit()
