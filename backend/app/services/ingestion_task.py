
import logging
from uuid import UUID

from app.core.database import SessionLocal
from app.services.ingestion_service import IngestionService

logger = logging.getLogger(__name__)


def run_ingestion_task(source_id: UUID, user_id: UUID) -> None:
    """Run ingestion with a dedicated database session."""
    db = SessionLocal()

    try:
        ingestion_service = IngestionService()
        ingestion_service.prepare_chunks_from_source(
            db=db,
            source_id=source_id,
            user_id=user_id,
        )
    except Exception:
        # IngestionService records expected processing failures.
        # Log unexpected failures without exposing internals to clients.
        logger.exception(
            "Background ingestion task failed for source_id=%s",
            source_id,
        )
    finally:
        db.close()
