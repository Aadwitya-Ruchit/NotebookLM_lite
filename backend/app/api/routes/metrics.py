"""Operational metrics endpoint for RAG pipeline observability."""

from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import require_admin_user
from app.core.metrics import metrics_collector
from app.models.user import User

router = APIRouter(prefix="/metrics", tags=["Metrics"])


@router.get("", response_model=dict[str, Any])
def get_operational_metrics(
    current_admin: User = Depends(require_admin_user),
) -> dict[str, Any]:
    """Return operational metrics for the RAG pipeline.

    Restricted to authorized administrators. Returns latency reservoirs,
    aggregate stats, RAG quality indicators, and LLM token counters.
    """
    return metrics_collector.get_summary()
