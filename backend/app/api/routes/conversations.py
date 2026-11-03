from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.repo.conversation_repo import ConversationRepository
from app.repo.message_repo import MessageRepository
from app.schemas.conversation import (
    ConversationCreate,
    ConversationResponse,
    MessageResponse,
)
from app.services.notebook_service import NotebookService

router = APIRouter(tags=["Conversations"])


@router.get(
    "/notebooks/{notebook_id}/conversations",
    response_model=list[ConversationResponse],
)
def list_conversations(
    notebook_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List all conversations belonging to the specified notebook."""
    NotebookService.get_notebook(
        db=db,
        notebook_id=notebook_id,
        user_id=current_user.id,
    )

    return ConversationRepository.list_by_notebook(
        db=db,
        notebook_id=notebook_id,
        user_id=current_user.id,
    )


@router.post(
    "/notebooks/{notebook_id}/conversations",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_conversation(
    notebook_id: UUID,
    conversation_in: ConversationCreate | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Explicitly create a new conversation for a notebook."""
    NotebookService.get_notebook(
        db=db,
        notebook_id=notebook_id,
        user_id=current_user.id,
    )

    title = conversation_in.title if conversation_in else None
    return ConversationRepository.create(
        db=db,
        notebook_id=notebook_id,
        user_id=current_user.id,
        title=title,
    )


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=list[MessageResponse],
)
@router.get(
    "/notebooks/{notebook_id}/conversations/{conversation_id}/messages",
    response_model=list[MessageResponse],
)
def list_messages(
    conversation_id: UUID,
    notebook_id: UUID | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Retrieve messages for a conversation in chronological order."""
    conversation = ConversationRepository.get_by_id_and_user(
        db=db,
        conversation_id=conversation_id,
        user_id=current_user.id,
    )

    if conversation is None or (
        notebook_id is not None and conversation.notebook_id != notebook_id
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    return MessageRepository.list_by_conversation(
        db=db,
        conversation_id=conversation_id,
        user_id=current_user.id,
    )


@router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
@router.delete(
    "/notebooks/{notebook_id}/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_conversation(
    conversation_id: UUID,
    notebook_id: UUID | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a conversation and all its associated messages."""
    conversation = ConversationRepository.get_by_id_and_user(
        db=db,
        conversation_id=conversation_id,
        user_id=current_user.id,
    )

    if conversation is None or (
        notebook_id is not None and conversation.notebook_id != notebook_id
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    ConversationRepository.delete(db=db, conversation=conversation)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
