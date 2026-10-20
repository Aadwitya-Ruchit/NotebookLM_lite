import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.models.notebooks import Notebook
from app.models.source import Source
from app.repo.source_repo import (
    create_source,
    get_source_by_id,
    delete_source,
)
from app.rag.vector_store import VectorStore
from app.core.config import settings

UPLOAD_DIR = Path("uploads")
MAX_FILE_SIZE = 10 * 1024 * 1024
ALLOWED_CONTENT_TYPE = "application/pdf"


def validate_pdf(file: UploadFile) -> None:
    if not file.filename or Path(file.filename).suffix.lower() != ".pdf":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF files are allowed",
        )

    if file.content_type != ALLOWED_CONTENT_TYPE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File must have application/pdf content type",
        )


def upload_source(
    db: Session,
    notebook_id: uuid.UUID,
    user_id: uuid.UUID,
    file: UploadFile,
) -> Source:
    notebook = db.query(Notebook).filter(
        Notebook.id == notebook_id,
        Notebook.user_id == user_id,
    ).first()

    if notebook is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notebook not found",
        )

    validate_pdf(file)

    file_bytes = file.file.read(MAX_FILE_SIZE + 1)

    if not file_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty",
        )

    if len(file_bytes) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="PDF must be 10 MB or smaller",
        )

    if not file_bytes.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is not a valid PDF",
        )

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    source_id = uuid.uuid4()
    safe_filename = f"{source_id}.pdf"
    file_path = UPLOAD_DIR / safe_filename

    source = Source(
        id=source_id,
        notebook_id=notebook.id,
        user_id=user_id,
        filename=Path(file.filename).name,
        file_path=str(file_path),
        file_size=len(file_bytes),
        file_type="pdf",
        status="PENDING",
    )

    try:
        with file_path.open("wb") as saved_file:
            saved_file.write(file_bytes)

        saved_source = create_source(db, source)
        return saved_source

    except Exception:
        file_path.unlink(missing_ok=True)
        db.rollback()
        raise




def delete_source_by_id(
    db: Session,
    source_id: uuid.UUID,
    user_id: uuid.UUID,
) -> None:
    source = get_source_by_id(
        db=db,
        source_id=source_id,
        user_id=user_id,
    )

    if source is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Source not found",
        )

    file_path = Path(source.file_path)
    quarantine_path = None

    if file_path.exists():
        quarantine_path = file_path.with_name(
            f".{file_path.name}.deleting"
        )
        file_path.replace(quarantine_path)

    try:
        vector_store = VectorStore(url=settings.QDRANT_URL)

        try:
            vector_store.delete_source_chunks(
                user_id=source.user_id,
                notebook_id=source.notebook_id,
                source_id=source.id,
            )
        finally:
            vector_store.close()

        delete_source(db, source)
        db.commit()

    except Exception:
        db.rollback()

        if (
            quarantine_path is not None
            and quarantine_path.exists()
            and not file_path.exists()
        ):
            quarantine_path.replace(file_path)

        raise

    if quarantine_path is not None:
        try:
            quarantine_path.unlink(missing_ok=True)
        except OSError:
            pass
