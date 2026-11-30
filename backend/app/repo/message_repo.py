from typing import Any
from uuid import UUID

from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation
from app.models.message import Message

VALID_ROLES = {"user", "assistant", "system"}


def validate_role(role: str) -> str:
    """Validate message role."""
    if not isinstance(role, str) or role.strip().lower() not in VALID_ROLES:
        raise ValueError(
            f"Invalid message role: '{role}'. Valid roles are: {', '.join(sorted(VALID_ROLES))}"
        )
    return role.strip().lower()


class MessageRepository:

    @staticmethod
    def list_by_conversation(
        db: Session,
        conversation_id: UUID,
        user_id: UUID,
        limit: int | None = None,
    ) -> list[Message]:
        if limit is not None:
            statement = (
                select(Message)
                .join(
                    Conversation,
                    Message.conversation_id == Conversation.id,
                )
                .where(
                    Conversation.id == conversation_id,
                    Conversation.user_id == user_id,
                )
                .order_by(
                    Message.created_at.desc(),
                    case((Message.role == "assistant", 0), else_=1).asc(),
                    Message.id.desc(),
                )
                .limit(limit)
            )

            # Reverse so callers receive messages in chronological order.
            messages = list(db.scalars(statement).all())
            return list(reversed(messages))

        statement = (
            select(Message)
            .join(
                Conversation,
                Message.conversation_id == Conversation.id,
            )
            .where(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
            )
            .order_by(
                Message.created_at.asc(),
                case((Message.role == "user", 0), else_=1).asc(),
                Message.id.asc(),
            )
        )
        return list(db.scalars(statement).all())

    @staticmethod
    def create(
        db: Session,
        conversation_id: UUID,
        role: str,
        content: str,
        citations: list[dict[str, Any]] | None = None,
        commit: bool = True,
    ) -> Message:
        validated_role = validate_role(role)
        if not content or not content.strip():
            raise ValueError("Message content must not be empty.")

        message = Message(
            conversation_id=conversation_id,
            role=validated_role,
            content=content.strip(),
            citations=citations or [],
        )

        db.add(message)
        if commit:
            db.commit()
            db.refresh(message)
        else:
            db.flush()

        return message
