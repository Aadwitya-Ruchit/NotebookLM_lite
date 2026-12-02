"""Tenant-safe retrieval of relevant notebook chunks."""

import logging
import time
from uuid import UUID

from app.core.logger import log_event
from app.core.metrics import metrics_collector
from app.core.config import settings
from app.rag.embedding_service import EmbeddingService, get_embedding_service
from app.rag.vector_store import VectorStore

logger = logging.getLogger(__name__)
_UNSET = object()


class Retriever:
    """Embed a query and retrieve chunks from an owned notebook."""

    def __init__(
        self,
        embedding_service: EmbeddingService | None = None,
        vector_store: VectorStore | None = None,
        score_threshold: float | None = _UNSET,
    ) -> None:
        self.embedding_service = embedding_service or get_embedding_service()
        # shortcut: per-request VectorStore client, upgrade to pooled client if connection overhead matters
        self.vector_store = vector_store or VectorStore(url=settings.QDRANT_URL)
        self.default_score_threshold = (
            getattr(settings, "RETRIEVAL_SCORE_THRESHOLD", None)
            if score_threshold is _UNSET
            else score_threshold
        )

    def retrieve(
        self,
        query: str,
        user_id: UUID,
        notebook_id: UUID,
        top_k: int = 5,
        score_threshold: float | None = _UNSET,
    ) -> list[dict]:
        """Return relevant chunks scoped to one user and notebook."""
        if not query or not query.strip():
            raise ValueError("Query must not be empty.")

        if not user_id or not notebook_id:
            raise ValueError("user_id and notebook_id are required.")

        if top_k <= 0:
            raise ValueError("top_k must be greater than zero.")

        nb_id_str = str(notebook_id)

        # 1. Query Embedding
        log_event(
            logger,
            event="query_embedding",
            status="started",
            notebook_id=nb_id_str,
            query_length=len(query.strip()),
        )
        t_embed_start = time.perf_counter()
        try:
            query_vector = self.embedding_service.embed_query(query)
            embed_duration_ms = round((time.perf_counter() - t_embed_start) * 1000, 2)
            metrics_collector.record_embedding(embed_duration_ms, success=True)
            log_event(
                logger,
                event="query_embedding",
                status="completed",
                duration_ms=embed_duration_ms,
                notebook_id=nb_id_str,
            )
        except Exception as exc:
            embed_duration_ms = round((time.perf_counter() - t_embed_start) * 1000, 2)
            metrics_collector.record_embedding(embed_duration_ms, success=False)
            log_event(
                logger,
                event="query_embedding",
                level=logging.ERROR,
                status="failed",
                duration_ms=embed_duration_ms,
                notebook_id=nb_id_str,
                error=type(exc).__name__,
            )
            raise

        # 2. Vector Search
        resolved_threshold = (
            self.default_score_threshold
            if score_threshold is _UNSET
            else score_threshold
        )
        log_event(
            logger,
            event="vector_search",
            status="started",
            notebook_id=nb_id_str,
            top_k=top_k,
            score_threshold=resolved_threshold,
        )
        t_search_start = time.perf_counter()
        try:
            results = self.vector_store.search(
                query_vector=query_vector,
                user_id=user_id,
                notebook_id=notebook_id,
                limit=top_k,
                score_threshold=resolved_threshold,
            )
            search_duration_ms = round((time.perf_counter() - t_search_start) * 1000, 2)
        except Exception as exc:
            search_duration_ms = round((time.perf_counter() - t_search_start) * 1000, 2)
            metrics_collector.record_vector_search(search_duration_ms, chunk_count=0, success=False)
            log_event(
                logger,
                event="vector_search",
                level=logging.ERROR,
                status="failed",
                duration_ms=search_duration_ms,
                notebook_id=nb_id_str,
                top_k=top_k,
                error=type(exc).__name__,
            )
            raise

        retrieved_chunks = []
        chunks_meta = []

        for result in results:
            payload = result.payload or {}
            text = payload.get("text")

            # Ignore malformed points rather than passing invalid context onward.
            if not isinstance(text, str) or not text.strip():
                continue

            metadata = {
                key: value
                for key, value in payload.items()
                if key != "text"
            }
            retrieved_chunks.append(
                {
                    "text": text,
                    "score": result.score,
                    "metadata": metadata,
                }
            )

            content_type = metadata.get("content_type", "source")
            chunk_info = {
                "chunk_id": str(getattr(result, "id", None) or metadata.get("chunk_id") or metadata.get("chunk_index") or ""),
                "content_type": content_type,
                "score": round(result.score, 4) if isinstance(result.score, (int, float)) else result.score,
            }
            if content_type == "note":
                chunk_info["note_id"] = str(metadata.get("note_id")) if metadata.get("note_id") else None
            else:
                chunk_info["source_id"] = str(metadata.get("source_id")) if metadata.get("source_id") else None
                chunk_info["page"] = metadata.get("page")

            chunks_meta.append(chunk_info)

        metrics_collector.record_vector_search(
            search_duration_ms, chunk_count=len(retrieved_chunks), success=True
        )
        log_event(
            logger,
            event="vector_search",
            status="completed",
            duration_ms=search_duration_ms,
            notebook_id=nb_id_str,
            top_k=top_k,
            retrieved_count=len(retrieved_chunks),
            chunks=chunks_meta,
        )

        return retrieved_chunks
