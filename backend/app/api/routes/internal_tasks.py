"""Internal OIDC-authenticated worker endpoint for Cloud Tasks PDF ingestion."""

from contextlib import contextmanager
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import create_engine, pool, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.correlation import request_id_var
from app.core.database import get_db
from app.repo.source_repo import get_source_by_id
from app.services.cloud_tasks import verify_cloud_tasks_oidc
from app.services.ingestion_service import IngestionService
from app.services.ingestion_task import _get_ingestion_semaphore

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/internal/tasks",
    tags=["Internal Tasks"],
)


class IngestTaskPayload(BaseModel):
    source_id: UUID
    user_id: UUID
    request_id: str | None = None


def get_ingestion_service() -> IngestionService:
    return IngestionService()


@contextmanager
def _advisory_lock_connection(db: Session):
    """Yield a dedicated AUTOCOMMIT connection for session-level advisory locks."""
    unpooled_url = (settings.DATABASE_URL_UNPOOLED or "").strip()
    if unpooled_url:
        lock_engine = create_engine(unpooled_url, poolclass=pool.NullPool)
        lock_conn = lock_engine.connect().execution_options(isolation_level="AUTOCOMMIT")
        try:
            yield lock_conn
        finally:
            try:
                lock_conn.close()
            finally:
                lock_engine.dispose()
    else:
        with db.get_bind().connect().execution_options(
            isolation_level="AUTOCOMMIT"
        ) as lock_conn:
            yield lock_conn


@router.post("/ingest", status_code=status.HTTP_200_OK)
def process_ingest_task(
    payload: IngestTaskPayload,
    db: Session = Depends(get_db),
    _claims: dict = Depends(verify_cloud_tasks_oidc),
    ingestion_service: IngestionService = Depends(get_ingestion_service),
    x_cloudtasks_taskretrycount: str | None = Header(default=None),
):
    """Idempotently ingest a queued PDF source from Cloud Tasks."""
    token = request_id_var.set(payload.request_id) if payload.request_id else None
    try:
        try:
            retry_count = max(0, int(x_cloudtasks_taskretrycount or "0"))
        except ValueError:
            retry_count = 0

        source = get_source_by_id(
            db=db,
            source_id=payload.source_id,
            user_id=payload.user_id,
        )
        if source is None:
            return {"status": "ignored", "reason": "source_not_found"}

        if source.status == "COMPLETED":
            return {"status": "already_completed"}

        lock_key = str(payload.source_id)
        # Prefer DATABASE_URL_UNPOOLED (direct connection) so session advisory locks never hit
        # PgBouncer transaction pooling; fall back to db's bind in local dev/tests.
        with _advisory_lock_connection(db) as lock_conn:
            acquired = bool(
                lock_conn.execute(
                    text("SELECT pg_try_advisory_lock(hashtext(:key))"),
                    {"key": lock_key},
                ).scalar()
            )
            if not acquired:
                return JSONResponse(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    content={"status": "retry", "reason": "ingestion_locked"},
                )

            try:
                db.expire_all()
                source = get_source_by_id(
                    db=db,
                    source_id=payload.source_id,
                    user_id=payload.user_id,
                )
                if source is None:
                    return {"status": "ignored", "reason": "source_not_found"}

                if source.status == "COMPLETED":
                    return {"status": "already_completed"}

                semaphore = _get_ingestion_semaphore()
                with semaphore:
                    try:
                        ingestion_service.prepare_chunks_from_source(
                            db=db,
                            source_id=payload.source_id,
                            user_id=payload.user_id,
                            allow_processing=True,
                        )
                        return {"status": "completed"}
                    except HTTPException as exc:
                        # Permanent client/PDF errors (corrupt, encrypted, empty, unsupported, missing file)
                        # already marked Source.status = FAILED; return 200 so Cloud Tasks stops retrying.
                        if exc.status_code in {
                            status.HTTP_400_BAD_REQUEST,
                            status.HTTP_404_NOT_FOUND,
                            status.HTTP_422_UNPROCESSABLE_CONTENT,
                        }:
                            return {"status": "failed_permanent"}
                        if retry_count + 1 >= settings.CLOUD_TASKS_MAX_ATTEMPTS:
                            return {"status": "failed_terminal"}
                        return JSONResponse(
                            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            content={"status": "retry"},
                        )
                    except Exception:
                        logger.exception(
                            "Cloud Tasks ingestion failed for source_id=%s retry_count=%s",
                            payload.source_id,
                            retry_count,
                        )
                        if retry_count + 1 >= settings.CLOUD_TASKS_MAX_ATTEMPTS:
                            return {"status": "failed_terminal"}
                        return JSONResponse(
                            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            content={"status": "retry"},
                        )
            finally:
                try:
                    lock_conn.execute(
                        text("SELECT pg_advisory_unlock(hashtext(:key))"),
                        {"key": lock_key},
                    )
                except Exception:
                    logger.warning(
                        "Failed to explicitly unlock advisory lock for source_id=%s",
                        payload.source_id,
                    )
    finally:
        vector_store = getattr(ingestion_service, "vector_store", None)
        if vector_store is not None and hasattr(vector_store, "close"):
            try:
                vector_store.close()
            except Exception:
                pass
        if token is not None:
            request_id_var.reset(token)
