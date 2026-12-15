import logging
import threading
from uuid import UUID

from app.core.config import settings
from app.core.correlation import request_id_var
from app.core.database import SessionLocal
from app.services.ingestion_service import IngestionService

logger = logging.getLogger(__name__)

_semaphore_lock = threading.Lock()
_semaphore_limit: int | None = None
_ingestion_semaphore: threading.BoundedSemaphore | None = None


def _get_ingestion_semaphore() -> threading.BoundedSemaphore:
    """Return a concurrency-bounding semaphore matching current settings."""
    global _semaphore_limit, _ingestion_semaphore
    limit = max(1, int(getattr(settings, "MAX_CONCURRENT_INGESTIONS", 2)))
    with _semaphore_lock:
        if _ingestion_semaphore is None or _semaphore_limit != limit:
            _ingestion_semaphore = threading.BoundedSemaphore(limit)
            _semaphore_limit = limit
        return _ingestion_semaphore


def run_ingestion_task(
    source_id: UUID,
    user_id: UUID,
    request_id: str | None = None,
) -> None:
    """Run bounded-concurrency ingestion with a dedicated DB session and correlation ID."""
    token = None
    if request_id:
        token = request_id_var.set(request_id)

    try:
        semaphore = _get_ingestion_semaphore()
        with semaphore:
            db = None
            ingestion_service = None
            try:
                db = SessionLocal()
                ingestion_service = IngestionService()
                ingestion_service.prepare_chunks_from_source(
                    db=db,
                    source_id=source_id,
                    user_id=user_id,
                    allow_processing=True,
                )
            except Exception:
                # IngestionService records expected processing failures.
                # Log unexpected failures without exposing internals to clients.
                logger.exception(
                    "Background ingestion task failed for source_id=%s",
                    source_id,
                )
            finally:
                vector_store = getattr(ingestion_service, "vector_store", None)
                if vector_store is not None and hasattr(vector_store, "close"):
                    try:
                        vector_store.close()
                    except Exception:
                        pass
                if db is not None:
                    db.close()
    finally:
        if token is not None:
            request_id_var.reset(token)
