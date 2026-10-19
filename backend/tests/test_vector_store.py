
from uuid import uuid4

from qdrant_client import QdrantClient

from app.rag.vector_store import VectorStore


def test_qdrant_collection_and_source_deletion():
    store = VectorStore(
        url="http://localhost:6333",
        collection_name=f"test_chunks_{uuid4().hex}",
        vector_size=3,
    )

    user_id = uuid4()
    notebook_id = uuid4()
    source_id = uuid4()

    try:
        store.ensure_collection()

        store.upsert_chunks(
            vectors=[[0.1, 0.2, 0.3]],
            payloads=[
                {
                    "text": "Test chunk",
                    "page": 1,
                    "chunk_index": 0,
                }
            ],
            user_id=user_id,
            notebook_id=notebook_id,
            source_id=source_id,
        )

        result = store.client.query_points(
            collection_name=store.collection_name,
            query=[0.1, 0.2, 0.3],
            query_filter=None,
            limit=1,
            with_payload=True,
        )

        assert len(result.points) == 1
        assert result.points[0].payload["user_id"] == str(user_id)
        assert result.points[0].payload["notebook_id"] == str(notebook_id)
        assert result.points[0].payload["source_id"] == str(source_id)

        store.delete_source_chunks(
            user_id=user_id,
            notebook_id=notebook_id,
            source_id=source_id,
        )

        result = store.client.query_points(
            collection_name=store.collection_name,
            query=[0.1, 0.2, 0.3],
            limit=1,
            with_payload=True,
        )

        assert len(result.points) == 0

    finally:
        store.client.delete_collection(store.collection_name)
        store.close()