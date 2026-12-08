from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.note import NoteCreate, NoteResponse, NoteUpdate
from app.services.note_service import NoteService


router = APIRouter(tags=["Notes"])


@router.get(
    "/notebooks/{notebook_id}/notes",
    response_model=list[NoteResponse],
)
def list_notes(
    notebook_id: UUID,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return NoteService.list_notes(
        db=db,
        notebook_id=notebook_id,
        user_id=current_user.id,
        skip=skip,
        limit=limit,
    )


@router.post(
    "/notebooks/{notebook_id}/notes",
    response_model=NoteResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_note(
    notebook_id: UUID,
    note_in: NoteCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return NoteService.create_note(
        db=db,
        notebook_id=notebook_id,
        user_id=current_user.id,
        note_in=note_in,
    )


@router.get(
    "/notebooks/{notebook_id}/notes/{note_id}",
    response_model=NoteResponse,
)
@router.get(
    "/notes/{note_id}",
    response_model=NoteResponse,
)
def get_note(
    note_id: UUID,
    notebook_id: UUID | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return NoteService.get_note(
        db=db,
        note_id=note_id,
        user_id=current_user.id,
        notebook_id=notebook_id,
    )


@router.patch(
    "/notebooks/{notebook_id}/notes/{note_id}",
    response_model=NoteResponse,
)
@router.patch(
    "/notes/{note_id}",
    response_model=NoteResponse,
)
def update_note(
    note_id: UUID,
    note_in: NoteUpdate,
    notebook_id: UUID | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return NoteService.update_note(
        db=db,
        note_id=note_id,
        user_id=current_user.id,
        note_in=note_in,
        notebook_id=notebook_id,
    )


@router.delete(
    "/notebooks/{notebook_id}/notes/{note_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
@router.delete(
    "/notes/{note_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_note(
    note_id: UUID,
    notebook_id: UUID | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    NoteService.delete_note(
        db=db,
        note_id=note_id,
        user_id=current_user.id,
        notebook_id=notebook_id,
    )

    return Response(status_code=status.HTTP_204_NO_CONTENT)
