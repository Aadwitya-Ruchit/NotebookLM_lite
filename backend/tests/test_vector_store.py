from uuid import uuid4
from unittest.mock import Mock

import pytest
from qdrant_client import QdrantClient, models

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


def test_tenant_isolation():
    store = VectorStore(
        url="http://localhost:6333",
        collection_name=f"test_chunks_{uuid4().hex}",
        vector_size=3,
    )

    user_a_id = uuid4()
    notebook_a_id = uuid4()
    source_a_id = uuid4()

    user_b_id = uuid4()
    notebook_b_id = uuid4()
    source_b_id = uuid4()

    try:
        store.ensure_collection()

        store.upsert_chunks(
            vectors=[[0.1, 0.2, 0.3]],
            payloads=[
                {
                    "text": "User A chunk",
                    "page": 1,
                    "chunk_index": 0,
                }
            ],
            user_id=user_a_id,
            notebook_id=notebook_a_id,
            source_id=source_a_id,
        )

        store.upsert_chunks(
            vectors=[[0.1, 0.2, 0.3]],
            payloads=[
                {
                    "text": "User B chunk",
                    "page": 1,
                    "chunk_index": 0,
                }
            ],
            user_id=user_b_id,
            notebook_id=notebook_b_id,
            source_id=source_b_id,
        )

        query_filter_a = models.Filter(
            must=[
                models.FieldCondition(
                    key="user_id",
                    match=models.MatchValue(value=str(user_a_id)),
                )
            ]
        )

        result_a = store.client.query_points(
            collection_name=store.collection_name,
            query=[0.1, 0.2, 0.3],
            query_filter=query_filter_a,
            limit=10,
            with_payload=True,
        )

        assert len(result_a.points) == 1
        assert result_a.points[0].payload["user_id"] == str(user_a_id)
        assert result_a.points[0].payload["notebook_id"] == str(notebook_a_id)
        assert result_a.points[0].payload["source_id"] == str(source_a_id)
        assert all(point.payload["user_id"] != str(user_b_id) for point in result_a.points)

        query_filter_b = models.Filter(
            must=[
                models.FieldCondition(
                    key="user_id",
                    match=models.MatchValue(value=str(user_b_id)),
                )
            ]
        )

        result_b = store.client.query_points(
            collection_name=store.collection_name,
            query=[0.1, 0.2, 0.3],
            query_filter=query_filter_b,
            limit=10,
            with_payload=True,
        )

        assert len(result_b.points) == 1
        assert result_b.points[0].payload["user_id"] == str(user_b_id)
        assert result_b.points[0].payload["notebook_id"] == str(notebook_b_id)
        assert result_b.points[0].payload["source_id"] == str(source_b_id)
        assert all(point.payload["user_id"] != str(user_a_id) for point in result_b.points)

    finally:
        store.client.delete_collection(store.collection_name)
        store.close()


def test_vector_store_search_tenant_and_notebook_isolation():
    store = VectorStore(
        url="http://localhost:6333",
        collection_name=f"test_chunks_{uuid4().hex}",
        vector_size=3,
    )

    user_a_id = uuid4()
    notebook_a1_id = uuid4()
    notebook_a2_id = uuid4()
    source_a1_id = uuid4()
    source_a2_id = uuid4()

    user_b_id = uuid4()
    notebook_b_id = uuid4()
    source_b_id = uuid4()

    try:
        store.ensure_collection()

        # User A in Notebook 1
        store.upsert_chunks(
            vectors=[[0.1, 0.2, 0.3]],
            payloads=[{"text": "User A in Notebook 1"}],
            user_id=user_a_id,
            notebook_id=notebook_a1_id,
            source_id=source_a1_id,
        )

        # User A in Notebook 2
        store.upsert_chunks(
            vectors=[[0.1, 0.2, 0.3]],
            payloads=[{"text": "User A in Notebook 2"}],
            user_id=user_a_id,
            notebook_id=notebook_a2_id,
            source_id=source_a2_id,
        )

        # User B in Notebook B
        store.upsert_chunks(
            vectors=[[0.1, 0.2, 0.3]],
            payloads=[{"text": "User B in Notebook B"}],
            user_id=user_b_id,
            notebook_id=notebook_b_id,
            source_id=source_b_id,
        )

        # User A searches in Notebook 1: must retrieve only Notebook 1's chunk
        results_a1 = store.search(
            query_vector=[0.1, 0.2, 0.3],
            user_id=user_a_id,
            notebook_id=notebook_a1_id,
            limit=10,
        )
        assert len(results_a1) == 1
        assert results_a1[0].payload["text"] == "User A in Notebook 1"
        assert results_a1[0].payload["user_id"] == str(user_a_id)
        assert results_a1[0].payload["notebook_id"] == str(notebook_a1_id)

        # User A searches in Notebook 2: must retrieve only Notebook 2's chunk
        results_a2 = store.search(
            query_vector=[0.1, 0.2, 0.3],
            user_id=user_a_id,
            notebook_id=notebook_a2_id,
            limit=10,
        )
        assert len(results_a2) == 1
        assert results_a2[0].payload["text"] == "User A in Notebook 2"
        assert results_a2[0].payload["user_id"] == str(user_a_id)
        assert results_a2[0].payload["notebook_id"] == str(notebook_a2_id)

        # User B searches in Notebook B: must retrieve only User B's chunk
        results_b = store.search(
            query_vector=[0.1, 0.2, 0.3],
            user_id=user_b_id,
            notebook_id=notebook_b_id,
            limit=10,
        )
        assert len(results_b) == 1
        assert results_b[0].payload["text"] == "User B in Notebook B"
        assert results_b[0].payload["user_id"] == str(user_b_id)
        assert results_b[0].payload["notebook_id"] == str(notebook_b_id)

    finally:
        store.client.delete_collection(store.collection_name)
        store.close()


def test_vector_store_search_fails_safely_without_tenant_ids():
    store = VectorStore(
        url="http://localhost:6333",
        collection_name="test_dummy",
        vector_size=3,
    )
    store.client = Mock()

    valid_user = uuid4()
    valid_notebook = uuid4()

    # Missing user_id
    with pytest.raises(ValueError, match="user_id and notebook_id are required"):
        store.search(
            query_vector=[0.1, 0.2, 0.3],
            user_id=None,
            notebook_id=valid_notebook,
        )

    # Missing notebook_id
    with pytest.raises(ValueError, match="user_id and notebook_id are required"):
        store.search(
            query_vector=[0.1, 0.2, 0.3],
            user_id=valid_user,
            notebook_id=None,
        )

    # Invalid query vector size
    with pytest.raises(ValueError, match="Each vector must contain 3 values"):
        store.search(
            query_vector=[0.1],
            user_id=valid_user,
            notebook_id=valid_notebook,
        )

    # Invalid limit
    with pytest.raises(ValueError, match="limit must be greater than zero"):
        store.search(
            query_vector=[0.1, 0.2, 0.3],
            user_id=valid_user,
            notebook_id=valid_notebook,
            limit=0,
        )

    # Crucial security check: Qdrant client query_points was NEVER called
    store.client.query_points.assert_not_called()


def test_delete_notebook_chunks():
    store = VectorStore(
        url="http://localhost:6333",
        collection_name=f"test_del_nb_{uuid4().hex}",
        vector_size=3,
    )

    user_id = uuid4()
    notebook_id = uuid4()
    other_notebook_id = uuid4()

    try:
        store.ensure_collection()

        # Insert chunks for target notebook
        store.upsert_chunks(
            vectors=[[0.1, 0.2, 0.3]],
            payloads=[{"text": "Chunk 1", "page": 1, "chunk_index": 0}],
            user_id=user_id,
            notebook_id=notebook_id,
            source_id=uuid4(),
        )

        # Insert chunks for other notebook
        store.upsert_chunks(
            vectors=[[0.7, 0.8, 0.9]],
            payloads=[{"text": "Other Chunk", "page": 1, "chunk_index": 0}],
            user_id=user_id,
            notebook_id=other_notebook_id,
            source_id=uuid4(),
        )

        store.delete_notebook_chunks(
            user_id=user_id,
            notebook_id=notebook_id,
        )

        # Target notebook chunks must be deleted
        res_deleted = store.search(
            query_vector=[0.1, 0.2, 0.3],
            user_id=user_id,
            notebook_id=notebook_id,
            limit=5,
        )
        assert len(res_deleted) == 0

        # Other notebook chunks must remain intact
        res_other = store.search(
            query_vector=[0.7, 0.8, 0.9],
            user_id=user_id,
            notebook_id=other_notebook_id,
            limit=5,
        )
        assert len(res_other) == 1

    finally:
        store.client.delete_collection(store.collection_name)
        store.close()


def test_ensure_collection_avoids_duplicate_payload_index_creation(monkeypatch):
    store = VectorStore(
        url="http://localhost:6333",
        collection_name=f"test_idx_{uuid4().hex}",
        vector_size=3,
    )

    try:
        store.ensure_collection()

        # Collection and indexes are created.
        info = store.client.get_collection(store.collection_name)
        indexes_after_first_call = set(info.payload_schema.keys())
        expected_indexes = {"user_id", "notebook_id", "source_id", "note_id", "content_type"}
        assert expected_indexes.issubset(indexes_after_first_call)

        create_index_mock = Mock(wraps=store.client.create_payload_index)
        monkeypatch.setattr(store.client, "create_payload_index", create_index_mock)

        # Calling ensure_collection again should NOT call create_payload_index again
        store.ensure_collection()
        create_index_mock.assert_not_called()

    finally:
        store.client.delete_collection(store.collection_name)
        store.close()


def test_delete_note_chunks():
    store = VectorStore(
        url="http://localhost:6333",
        collection_name=f"test_note_{uuid4().hex}",
        vector_size=3,
    )

    user_id = uuid4()
    notebook_id = uuid4()
    note_id = uuid4()
    other_note_id = uuid4()

    try:
        store.ensure_collection()

        # Insert chunks for note 1
        store.upsert_chunks(
            vectors=[[0.1, 0.2, 0.3]],
            payloads=[{"text": "Note 1 text"}],
            user_id=user_id,
            notebook_id=notebook_id,
            note_id=note_id,
            content_type="note",
        )

        # Insert chunks for note 2
        store.upsert_chunks(
            vectors=[[0.1, 0.2, 0.3]],
            payloads=[{"text": "Note 2 text"}],
            user_id=user_id,
            notebook_id=notebook_id,
            note_id=other_note_id,
            content_type="note",
        )

        # Delete note 1
        store.delete_note_chunks(
            user_id=user_id,
            notebook_id=notebook_id,
            note_id=note_id,
        )

        res = store.search(
            query_vector=[0.1, 0.2, 0.3],
            user_id=user_id,
            notebook_id=notebook_id,
            limit=5,
        )

        assert len(res) == 1
        assert res[0].payload["text"] == "Note 2 text"
        assert res[0].payload["note_id"] == str(other_note_id)

    finally:
        store.client.delete_collection(store.collection_name)
        store.close()


def test_vector_store_score_threshold_filtering_and_validation():
    store = VectorStore(
        url="http://localhost:6333",
        collection_name=f"test_thresh_{uuid4().hex}",
        vector_size=3,
    )
    user_id = uuid4()
    notebook_id = uuid4()
    source_id = uuid4()

    try:
        store.ensure_collection()
        store.upsert_chunks(
            vectors=[[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
            payloads=[
                {"text": "Relevant exact match", "page": 1, "chunk_index": 0},
                {"text": "Orthogonal irrelevant match", "page": 2, "chunk_index": 1},
            ],
            user_id=user_id,
            notebook_id=notebook_id,
            source_id=source_id,
        )

        filtered = store.search(
            query_vector=[1.0, 0.0, 0.0],
            user_id=user_id,
            notebook_id=notebook_id,
            limit=5,
            score_threshold=0.30,
        )
        assert len(filtered) == 1
        assert filtered[0].payload["text"] == "Relevant exact match"

        none_match = store.search(
            query_vector=[0.0, 0.0, 1.0],
            user_id=user_id,
            notebook_id=notebook_id,
            limit=5,
            score_threshold=0.30,
        )
        assert none_match == []

        for bad in (-0.1, 1.1, True):
            with pytest.raises(ValueError, match="score_threshold"):
                store.search(
                    query_vector=[1.0, 0.0, 0.0],
                    user_id=user_id,
                    notebook_id=notebook_id,
                    score_threshold=bad,
                )
    finally:
        store.client.delete_collection(store.collection_name)
        store.close()
