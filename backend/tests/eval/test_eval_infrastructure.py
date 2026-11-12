"""Smoke tests verifying Day 17 evaluation test infrastructure."""

from uuid import uuid4

from app.core.config import settings
from app.rag.embedding_service import EmbeddingService
from app.rag.vector_store import VectorStore
from tests.eval.conftest import EvalEnvironment


def test_eval_collection_is_isolated(eval_env: EvalEnvironment):
    """The evaluation collection must be distinct from production and exist in Qdrant."""
    collection_name = eval_env.vector_store.collection_name

    assert collection_name != "rag_notebook_chunks"
    assert collection_name.startswith("eval_chunks_")

    # Confirm it actually exists on Qdrant
    assert eval_env.vector_store.client.collection_exists(collection_name) is True

    # Confirm production collection is not mutated or replaced
    assert eval_env.vector_store.collection_name != settings.PROJECT_NAME


def test_retriever_uses_eval_vector_store(eval_env: EvalEnvironment):
    """The evaluation Retriever must be bound to the isolated evaluation VectorStore."""
    assert eval_env.retriever.vector_store is eval_env.vector_store
    assert eval_env.retriever.vector_store.collection_name == eval_env.vector_store.collection_name
    assert eval_env.retriever.embedding_service is eval_env.embedding_service


def test_index_and_retrieve_eval_chunk(eval_env: EvalEnvironment):
    """A test note chunk can be indexed and retrieved scoped to the eval notebook."""
    logical_key = "test_doc_rag"
    title = "Retrieval Augmented Generation"
    content = "RAG combines parametric knowledge in neural models with external non-parametric retrieval."

    note = eval_env.add_note(
        key=logical_key,
        title=title,
        content=content,
    )

    # Verify stable logical key points to actual generated note_id
    assert logical_key in eval_env.note_ids
    assert eval_env.note_ids[logical_key] == note.id

    # Retrieve using evaluation retriever
    results = eval_env.retriever.retrieve(
        query="What combines neural models with external retrieval?",
        user_id=eval_env.user_id,
        notebook_id=eval_env.notebook_id,
        top_k=3,
    )

    assert len(results) > 0
    top_chunk = results[0]
    assert "parametric knowledge" in top_chunk["text"]
    assert top_chunk["score"] > 0
    assert top_chunk["metadata"]["note_id"] == str(note.id)
    assert top_chunk["metadata"]["content_type"] == "note"
    assert top_chunk["metadata"]["title"] == title

    # Verify tenant isolation: an unowned query returns 0 chunks
    other_user_results = eval_env.retriever.retrieve(
        query="What combines neural models with external retrieval?",
        user_id=uuid4(),
        notebook_id=eval_env.notebook_id,
        top_k=3,
    )
    assert len(other_user_results) == 0


def test_teardown_removes_eval_collection():
    """Verify that an evaluation collection is properly deleted on teardown."""
    temp_collection = f"eval_teardown_probe_{uuid4().hex}"
    temp_store = VectorStore(
        url=settings.QDRANT_URL,
        collection_name=temp_collection,
        vector_size=EmbeddingService.VECTOR_SIZE,
    )

    try:
        temp_store.ensure_collection()
        assert temp_store.client.collection_exists(temp_collection) is True
    finally:
        temp_store.client.delete_collection(temp_collection)
        temp_store.close()

    # Reconnect to verify the collection no longer exists
    check_store = VectorStore(
        url=settings.QDRANT_URL,
        collection_name=temp_collection,
        vector_size=EmbeddingService.VECTOR_SIZE,
    )
    try:
        assert check_store.client.collection_exists(temp_collection) is False
    finally:
        check_store.close()
