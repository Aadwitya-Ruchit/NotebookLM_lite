
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.rag.retriever import Retriever


class FakeEmbeddingService:
    def __init__(self):
        self.received_query = None

    def embed_query(self, text):
        self.received_query = text
        return [0.1] * 384


class FakeVectorStore:
    def __init__(self, results=None):
        self.results = results or []
        self.search_args = None

    def search(self, **kwargs):
        self.search_args = kwargs
        return self.results


def make_retriever(results=None):
    embedding = FakeEmbeddingService()
    vector_store = FakeVectorStore(results)
    retriever = Retriever(embedding, vector_store)
    return retriever, embedding, vector_store


def test_retrieve_uses_embedding_and_tenant_filters():
    user_id = uuid4()
    notebook_id = uuid4()

    result = SimpleNamespace(
        payload={
            "text": "RAG combines retrieval with generation.",
            "source_id": "source-1",
            "page": 3,
        },
        score=0.91,
    )

    retriever, embedding, vector_store = make_retriever([result])

    chunks = retriever.retrieve(
        "What is RAG?",
        user_id,
        notebook_id,
        top_k=3,
    )

    assert embedding.received_query == "What is RAG?"
    assert vector_store.search_args["query_vector"] == [0.1] * 384
    assert vector_store.search_args["user_id"] == user_id
    assert vector_store.search_args["notebook_id"] == notebook_id
    assert vector_store.search_args["limit"] == 3

    assert chunks == [
        {
            "text": "RAG combines retrieval with generation.",
            "score": 0.91,
            "metadata": {
                "source_id": "source-1",
                "page": 3,
            },
        }
    ]


@pytest.mark.parametrize("query", ["", "   "])
def test_retrieve_rejects_empty_query(query):
    retriever, _, vector_store = make_retriever()

    with pytest.raises(ValueError, match="Query"):
        retriever.retrieve(query, uuid4(), uuid4())

    assert vector_store.search_args is None


@pytest.mark.parametrize("top_k", [0, -1])
def test_retrieve_rejects_invalid_top_k(top_k):
    retriever, _, vector_store = make_retriever()

    with pytest.raises(ValueError, match="top_k"):
        retriever.retrieve("Question", uuid4(), uuid4(), top_k=top_k)

    assert vector_store.search_args is None


def test_retrieve_skips_missing_or_invalid_text():
    results = [
        SimpleNamespace(payload={"page": 1}, score=0.8),
        SimpleNamespace(payload={"text": "   "}, score=0.7),
        SimpleNamespace(payload=None, score=0.6),
    ]

    retriever, _, _ = make_retriever(results)

    assert retriever.retrieve("Question", uuid4(), uuid4()) == []


def test_retrieve_returns_empty_list_when_nothing_matches():
    retriever, _, _ = make_retriever()

    assert retriever.retrieve("Question", uuid4(), uuid4()) == []


def test_retriever_default_uses_settings_qdrant_url(monkeypatch):
    """Verify Retriever defaults use the configured QDRANT_URL from settings."""
    from app.core.config import settings

    custom_url = "http://qdrant-prod:6333"
    monkeypatch.setattr(settings, "QDRANT_URL", custom_url)

    retriever = Retriever()
    assert retriever.vector_store.url == custom_url


def test_retriever_forwards_configured_and_override_score_threshold():
    retriever, _, vector_store = make_retriever()
    retriever.retrieve("Question", uuid4(), uuid4(), top_k=5)
    assert vector_store.search_args["score_threshold"] == 0.30

    retriever.retrieve("Question", uuid4(), uuid4(), top_k=5, score_threshold=None)
    assert vector_store.search_args["score_threshold"] is None
