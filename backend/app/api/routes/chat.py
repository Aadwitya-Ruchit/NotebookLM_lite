
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.chat_service import ChatService
from app.services.notebook_service import NotebookService
from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)

    @field_validator("message", mode="before")
    @classmethod
    def strip_message(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value


router = APIRouter(prefix="/notebooks", tags=["Chat"])


@router.post("/{notebook_id}/chat", response_model=ChatResponse)
def chat_with_notebook(
    notebook_id: UUID,
    chat_in: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Verify that the notebook belongs to the authenticated user.
    NotebookService.get_notebook(
        db=db,
        notebook_id=notebook_id,
        user_id=current_user.id,
    )

    chat_service = ChatService()

    result = chat_service.answer(
        question=chat_in.message,
        user_id=current_user.id,
        notebook_id=notebook_id,
    )

    return result