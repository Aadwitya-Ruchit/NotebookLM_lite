
"""Tenant-safe retrieval of relevant notebook chunks."""

from uuid import UUID

from app.rag.embedding_service import EmbeddingService
from app.rag.vector_store import VectorStore


class Retriever:
    """Embed a query and retrieve chunks from an owned notebook."""

    def __init__(
        self,
        embedding_service: EmbeddingService | None = None,
        vector_store: VectorStore | None = None,
    ) -> None:
        self.embedding_service = embedding_service or EmbeddingService()
        self.vector_store = vector_store or VectorStore()

    def retrieve(
        self,
        query: str,
        user_id: UUID,
        notebook_id: UUID,
        top_k: int = 5,
    ) -> list[dict]:
        """Return relevant chunks scoped to one user and notebook."""
        if not query or not query.strip():
            raise ValueError("Query must not be empty.")

        if not user_id or not notebook_id:
            raise ValueError("user_id and notebook_id are required.")

        if top_k <= 0:
            raise ValueError("top_k must be greater than zero.")

        query_vector = self.embedding_service.embed_query(query)

        results = self.vector_store.search(
            query_vector=query_vector,
            user_id=user_id,
            notebook_id=notebook_id,
            limit=top_k,
        )

        retrieved_chunks = []

        for result in results:
            payload = result.payload or {}
            text = payload.get("text")

            # Ignore malformed points rather than passing invalid context onward.
            if not isinstance(text, str) or not text.strip():
                continue

            retrieved_chunks.append(
                {
                    "text": text,
                    "score": result.score,
                    "metadata": {
                        key: value
                        for key, value in payload.items()
                        if key != "text"
                    },
                }
            )

        return retrieved_chunks
