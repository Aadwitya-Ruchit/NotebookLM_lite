from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.rag.vector_store import VectorStore

router = APIRouter()


@router.get("/health")
def health_check():
    return {"status": "ok"}


@router.get("/health/ready")
def readiness_check(db: Session = Depends(get_db)):
    """Verify PostgreSQL and Qdrant connectivity without exposing secrets."""
    checks = {"database": "ok", "qdrant": "ok"}

    try:
        db.execute(text("SELECT 1"))
    except Exception:
        checks["database"] = "error"

    vector_store = None
    try:
        vector_store = VectorStore(url=settings.QDRANT_URL)
        vector_store.client.get_collections()
    except Exception:
        checks["qdrant"] = "error"
    finally:
        if vector_store is not None:
            try:
                vector_store.close()
            except Exception:
                pass

    if any(value != "ok" for value in checks.values()):
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "degraded", "checks": checks},
        )

    return {"status": "ok", "checks": checks}
