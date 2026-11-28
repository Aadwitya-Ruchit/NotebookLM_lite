
from app.rag.embedding_service import EmbeddingService


def test_embedding_generation():
    service = EmbeddingService()
    vectors = service.embed_texts(["RAG retrieves relevant document chunks."])

    assert len(vectors) == 1
    assert len(vectors[0]) == 384
    assert all(isinstance(value, float) for value in vectors[0])
    assert all(value == value for value in vectors[0])  # Reject NaN


def test_empty_input_returns_empty_list():
    service = EmbeddingService()
    assert service.embed_texts([]) == []


def test_whitespace_input_is_rejected():
    service = EmbeddingService()

    try:
        service.embed_texts(["   "])
        assert False, "Expected ValueError"
    except ValueError as exc:
        assert "must not be empty" in str(exc)


def test_get_embedding_service_singleton_lifecycle():
    """Verify get_embedding_service caches the model instance across calls and services."""
    from app.rag.embedding_service import get_embedding_service
    from app.rag.retriever import Retriever
    from app.services.ingestion_service import IngestionService

    s1 = get_embedding_service()
    s2 = get_embedding_service()
    assert s1 is s2
    assert s1.model is s2.model

    r1 = Retriever()
    r2 = Retriever()
    assert r1.embedding_service is r2.embedding_service

    i1 = IngestionService()
    i2 = IngestionService()
    assert i1.embedding_service is i2.embedding_service
    assert r1.embedding_service is i1.embedding_service