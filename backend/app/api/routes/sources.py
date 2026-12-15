from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.correlation import get_request_id
from app.core.database import get_db
from app.models.user import User
from app.schemas.source import SourceResponse
from app.services.cloud_tasks import enqueue_ingestion_task
from app.services.source_service import (
    upload_source,
    delete_source_by_id,
)
from app.repo.source_repo import get_sources_by_notebook
from app.services.ingestion_task import run_ingestion_task


def get_ingestion_task():
    return run_ingestion_task


def get_task_enqueuer():
    return enqueue_ingestion_task


router = APIRouter(
    prefix="/notebooks/{notebook_id}/sources",
    tags=["Sources"],
)


@router.post(
    "",
    response_model=SourceResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def upload_notebook_source(
    notebook_id: UUID,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ingestion_task=Depends(get_ingestion_task),
    task_enqueuer=Depends(get_task_enqueuer),
):
    source = upload_source(
        db=db,
        notebook_id=notebook_id,
        user_id=current_user.id,
        file=file,
    )

    request_id = get_request_id()
    if settings.TASK_DISPATCHER.strip().lower() == "cloud_tasks":
        try:
            task_enqueuer(
                source_id=source.id,
                user_id=current_user.id,
                request_id=request_id,
            )
        except Exception as exc:
            source.status = "FAILED"
            source.error_message = "Failed to enqueue ingestion task"
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Failed to enqueue ingestion task",
            ) from exc
    else:
        background_tasks.add_task(
            ingestion_task,
            source_id=source.id,
            user_id=current_user.id,
            request_id=request_id,
        )

    return source


@router.get("", response_model=list[SourceResponse])
def list_notebook_sources(
    notebook_id: UUID,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.models.notebooks import Notebook

    notebook = db.query(Notebook).filter(
        Notebook.id == notebook_id,
        Notebook.user_id == current_user.id,
    ).first()

    if notebook is None:
        from fastapi import HTTPException, status

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notebook not found",
        )

    sources = get_sources_by_notebook(
        db=db,
        notebook_id=notebook_id,
        user_id=current_user.id,
    )

    return sources[skip : skip + limit]


@router.delete("/{source_id}", status_code=204)
def delete_notebook_source(
    notebook_id: UUID,
    source_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Confirm the source belongs to this user's notebook.
    from app.models.source import Source

    source = db.query(Source).filter(
        Source.id == source_id,
        Source.notebook_id == notebook_id,
        Source.user_id == current_user.id,
    ).first()

    if source is None:
        from fastapi import HTTPException
        raise HTTPException(
            status_code=404,
            detail="Source not found",
        )

    delete_source_by_id(
        db=db,
        source_id=source_id,
        user_id=current_user.id,
    )