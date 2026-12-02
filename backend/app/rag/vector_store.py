"""Qdrant vector storage with tenant-safe payload filtering."""

from uuid import UUID, uuid4

from qdrant_client import QdrantClient, models

from app.core.config import settings


class VectorStore:
    """Store and retrieve embedded chunks in Qdrant."""

    def __init__(
        self,
        url: str | None = None,
        collection_name: str | None = None,
        vector_size: int = 384,
    ) -> None:
        if vector_size <= 0:
            raise ValueError("vector_size must be greater than zero.")

        self.collection_name = collection_name or getattr(settings, "QDRANT_COLLECTION", "rag_notebook_chunks")
        self.vector_size = vector_size
        qdrant_url = url or getattr(settings, "QDRANT_URL", "http://localhost:6333")
        self.url = qdrant_url
        qdrant_timeout = getattr(settings, "QDRANT_TIMEOUT", 10)
        qdrant_api_key = getattr(settings, "QDRANT_API_KEY", "") or None
        self.client = QdrantClient(
            url=qdrant_url,
            api_key=qdrant_api_key,
            timeout=qdrant_timeout,
        )

    def ensure_collection(self) -> None:
        """Create the collection and ensure required payload indexes exist."""
        existing_indexes = {}
        if not self.client.collection_exists(self.collection_name):
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=models.VectorParams(
                    size=self.vector_size,
                    distance=models.Distance.COSINE,
                ),
            )
        else:
            try:
                collection_info = self.client.get_collection(self.collection_name)
                payload_schema = getattr(collection_info, "payload_schema", None)
                if isinstance(payload_schema, dict):
                    existing_indexes = payload_schema
            except Exception:
                existing_indexes = {}

        # Ensure required payload indexes exist without duplicate creation calls.
        for field_name in (
            "user_id",
            "notebook_id",
            "source_id",
            "note_id",
            "content_type",
        ):
            if field_name not in existing_indexes:
                self.client.create_payload_index(
                    collection_name=self.collection_name,
                    field_name=field_name,
                    field_schema=models.PayloadSchemaType.KEYWORD,
                )

    def upsert_chunks(
        self,
        *,
        vectors: list[list[float]],
        payloads: list[dict],
        user_id: UUID,
        notebook_id: UUID,
        source_id: UUID | None = None,
        note_id: UUID | None = None,
        content_type: str = "source",
    ) -> None:
        """Store vectors with trusted ownership and content metadata."""
        if len(vectors) != len(payloads):
            raise ValueError(
                "Each payload must have one corresponding vector."
            )

        if content_type not in {"source", "note"}:
            raise ValueError("content_type must be 'source' or 'note'.")

        if content_type == "source" and source_id is None:
            raise ValueError("source_id is required for source chunks.")

        if content_type == "note" and note_id is None:
            raise ValueError("note_id is required for note chunks.")

        if not vectors:
            return

        points = []

        for vector, payload in zip(vectors, payloads):
            if len(vector) != self.vector_size:
                raise ValueError(
                    f"Each vector must contain {self.vector_size} values."
                )

            # Ownership and identity fields come from trusted arguments.
            # Do not allow payload data to override them.
            trusted_payload = {
                **payload,
                "user_id": str(user_id),
                "notebook_id": str(notebook_id),
                "content_type": content_type,
            }

            if content_type == "source":
                trusted_payload["source_id"] = str(source_id)
                trusted_payload.pop("note_id", None)
            else:
                trusted_payload["note_id"] = str(note_id)
                trusted_payload.pop("source_id", None)

            points.append(
                models.PointStruct(
                    id=uuid4(),
                    vector=vector,
                    payload=trusted_payload,
                )
            )

        self.client.upsert(
            collection_name=self.collection_name,
            points=points,
            wait=True,
        )

    def delete_source_chunks(
        self,
        *,
        user_id: UUID,
        notebook_id: UUID,
        source_id: UUID,
    ) -> None:
        """Delete only vectors belonging to this user's PDF source."""
        if not self.client.collection_exists(self.collection_name):
            return

        ownership_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="user_id",
                    match=models.MatchValue(value=str(user_id)),
                ),
                models.FieldCondition(
                    key="notebook_id",
                    match=models.MatchValue(value=str(notebook_id)),
                ),
                models.FieldCondition(
                    key="source_id",
                    match=models.MatchValue(value=str(source_id)),
                ),
            ]
        )

        self.client.delete(
            collection_name=self.collection_name,
            points_selector=models.FilterSelector(
                filter=ownership_filter,
            ),
            wait=True,
        )

    def delete_note_chunks(
        self,
        *,
        user_id: UUID,
        notebook_id: UUID,
        note_id: UUID,
    ) -> None:
        """Delete only vectors belonging to this user's notebook note."""
        if not self.client.collection_exists(self.collection_name):
            return

        ownership_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="user_id",
                    match=models.MatchValue(value=str(user_id)),
                ),
                models.FieldCondition(
                    key="notebook_id",
                    match=models.MatchValue(value=str(notebook_id)),
                ),
                models.FieldCondition(
                    key="note_id",
                    match=models.MatchValue(value=str(note_id)),
                ),
                models.FieldCondition(
                    key="content_type",
                    match=models.MatchValue(value="note"),
                ),
            ]
        )

        self.client.delete(
            collection_name=self.collection_name,
            points_selector=models.FilterSelector(
                filter=ownership_filter,
            ),
            wait=True,
        )

    def delete_notebook_chunks(
        self,
        *,
        user_id: UUID,
        notebook_id: UUID,
    ) -> None:
        """Delete vectors belonging to this user's notebook."""
        if not self.client.collection_exists(self.collection_name):
            return

        ownership_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="user_id",
                    match=models.MatchValue(value=str(user_id)),
                ),
                models.FieldCondition(
                    key="notebook_id",
                    match=models.MatchValue(value=str(notebook_id)),
                ),
            ]
        )

        self.client.delete(
            collection_name=self.collection_name,
            points_selector=models.FilterSelector(
                filter=ownership_filter,
            ),
            wait=True,
        )

    def search(
        self,
        *,
        query_vector: list[float],
        user_id: UUID,
        notebook_id: UUID,
        limit: int = 5,
        score_threshold: float | None = None,
    ) -> list[models.ScoredPoint]:
        """Retrieve chunks strictly scoped to the authenticated user and notebook."""
        if not user_id or not notebook_id:
            raise ValueError(
                "user_id and notebook_id are required for vector search."
            )

        if len(query_vector) != self.vector_size:
            raise ValueError(
                f"Each vector must contain {self.vector_size} values."
            )

        if limit <= 0:
            raise ValueError("limit must be greater than zero.")

        if score_threshold is not None:
            if (
                isinstance(score_threshold, bool)
                or not isinstance(score_threshold, (int, float))
                or not 0.0 <= float(score_threshold) <= 1.0
            ):
                raise ValueError("score_threshold must be between 0.0 and 1.0.")
            score_threshold = float(score_threshold)

        if not self.client.collection_exists(self.collection_name):
            return []

        tenant_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="user_id",
                    match=models.MatchValue(value=str(user_id)),
                ),
                models.FieldCondition(
                    key="notebook_id",
                    match=models.MatchValue(value=str(notebook_id)),
                ),
            ]
        )

        result = self.client.query_points(
            collection_name=self.collection_name,
            query=query_vector,
            query_filter=tenant_filter,
            limit=limit,
            score_threshold=score_threshold,
            with_payload=True,
        )

        return result.points

    def close(self) -> None:
        """Release the Qdrant client resources."""
        self.client.close()
