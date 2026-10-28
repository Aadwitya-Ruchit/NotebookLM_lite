
"""Qdrant vector storage with tenant-safe payload filtering."""

from uuid import UUID, uuid4

from qdrant_client import QdrantClient, models


class VectorStore:
    """Store and retrieve embedded chunks in Qdrant."""

    def __init__(
        self,
        url: str = "http://localhost:6333",
        collection_name: str = "rag_notebook_chunks",
        vector_size: int = 384,
    ) -> None:
        if vector_size <= 0:
            raise ValueError("vector_size must be greater than zero.")

        self.collection_name = collection_name
        self.vector_size = vector_size
        self.client = QdrantClient(url=url)

    def ensure_collection(self) -> None:
        """Create the collection if it does not exist."""
        if self.client.collection_exists(self.collection_name):
            return

        self.client.create_collection(
            collection_name=self.collection_name,
            vectors_config=models.VectorParams(
                size=self.vector_size,
                distance=models.Distance.COSINE,
            ),
        )

        # Enable efficient filtering by ownership identifiers.
        for field_name in ("user_id", "notebook_id", "source_id"):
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
        source_id: UUID,
    ) -> None:
        """Store vectors while enforcing trusted ownership metadata."""
        if len(vectors) != len(payloads):
            raise ValueError("Each payload must have one corresponding vector.")

        if not vectors:
            return

        points = []

        for vector, payload in zip(vectors, payloads):
            if len(vector) != self.vector_size:
                raise ValueError(
                    f"Each vector must contain {self.vector_size} values."
                )

            # Ownership values come from trusted arguments, not caller payloads.
            trusted_payload = {
                **payload,
                "user_id": str(user_id),
                "notebook_id": str(notebook_id),
                "source_id": str(source_id),
            }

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
        """Delete only vectors belonging to this user's source."""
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

    def delete_notebook_chunks(
        self,
        *,
        user_id: UUID,
        notebook_id: UUID,
    ) -> None:
        """Delete only vectors belonging to this user's notebook."""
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
    ) -> list[models.ScoredPoint]:
        """Retrieve chunks strictly scoped to the authenticated user and notebook."""
        if not user_id or not notebook_id:
            raise ValueError("user_id and notebook_id are required for vector search.")

        if len(query_vector) != self.vector_size:
            raise ValueError(
                f"Each vector must contain {self.vector_size} values."
            )

        if limit <= 0:
            raise ValueError("limit must be greater than zero.")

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
            with_payload=True,
        )

        return result.points

    def close(self) -> None:
        """Release the Qdrant client resources."""
        self.client.close()
