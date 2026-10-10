
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.notebook import (
    NotebookCreate,
    NotebookResponse,
    NotebookUpdate,
)
from app.services.notebook_service import NotebookService


router = APIRouter(prefix="/notebooks", tags=["Notebooks"])


@router.get("", response_model=list[NotebookResponse])
def list_notebooks(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return NotebookService.list_notebooks(
        db=db,
        user_id=current_user.id,
        skip=skip,
        limit=limit,
    )


@router.post(
    "",
    response_model=NotebookResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_notebook(
    notebook_in: NotebookCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return NotebookService.create_notebook(
        db=db,
        user_id=current_user.id,
        notebook_in=notebook_in,
    )


@router.get("/{notebook_id}", response_model=NotebookResponse)
def get_notebook(
    notebook_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return NotebookService.get_notebook(
        db=db,
        notebook_id=notebook_id,
        user_id=current_user.id,
    )


@router.patch("/{notebook_id}", response_model=NotebookResponse)
def update_notebook(
    notebook_id: UUID,
    notebook_in: NotebookUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return NotebookService.update_notebook(
        db=db,
        notebook_id=notebook_id,
        user_id=current_user.id,
        notebook_in=notebook_in,
    )


@router.delete(
    "/{notebook_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_notebook(
    notebook_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    NotebookService.delete_notebook(
        db=db,
        notebook_id=notebook_id,
        user_id=current_user.id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
