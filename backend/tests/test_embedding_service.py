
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