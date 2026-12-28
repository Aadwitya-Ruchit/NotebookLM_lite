"""Deterministic abstention and no-context fallback tests for ChatService."""

from unittest.mock import Mock
from uuid import uuid4

from app.rag.context_builder import ContextBuilder
from app.services.chat_service import ChatService
from tests.eval.citation_validator import validate_citations
from tests.eval.conftest import EvalEnvironment, load_eval_dataset


def test_abstention_on_no_retrieved_chunks():
    """Empty retrieval must return fallback message, empty sources, and skip LLM."""
    retriever = Mock()
    retriever.retrieve.return_value = []

    llm_provider = Mock()
    service = ChatService(
        retriever=retriever,
        context_builder=ContextBuilder(),
        llm_provider=llm_provider,
    )

    result = service.answer(
        question="What is the JVM garbage collection configuration?",
        user_id=uuid4(),
        notebook_id=uuid4(),
    )

    assert result["answer"] == (
        "I couldn't find relevant information in this notebook "
        "to answer your question."
    )
    assert result["sources"] == []
    llm_provider.generate.assert_not_called()


def test_abstention_on_empty_context_from_whitespace_chunks():
    """Whitespace-only chunks yield empty context, trigger fallback, and skip LLM."""
    retriever = Mock()
    retriever.retrieve.return_value = [
        {
            "text": "   \n\t  ",
            "score": 0.92,
            "metadata": {
                "content_type": "source",
                "source_id": "src-empty-1",
                "filename": "blank.pdf",
                "page": 1,
            },
        }
    ]

    llm_provider = Mock()
    service = ChatService(
        retriever=retriever,
        context_builder=ContextBuilder(),
        llm_provider=llm_provider,
    )

    result = service.answer(
        question="Summarize the blank document.",
        user_id=uuid4(),
        notebook_id=uuid4(),
    )

    assert result["answer"] == (
        "I couldn't find usable information in this notebook "
        "to answer your question."
    )
    assert result["sources"] == []
    llm_provider.generate.assert_not_called()


def test_abstention_on_empty_notebook_with_real_retriever(eval_env: EvalEnvironment):
    """Real Retriever against an empty notebook returns no chunks and triggers fallback."""
    llm_provider = Mock()
    service = ChatService(
        retriever=eval_env.retriever,
        context_builder=ContextBuilder(),
        llm_provider=llm_provider,
    )

    result = service.answer(
        question="What is the default MemTable threshold?",
        user_id=eval_env.user_id,
        notebook_id=eval_env.notebook_id,
    )

    assert result["answer"] == (
        "I couldn't find relevant information in this notebook "
        "to answer your question."
    )
    assert result["sources"] == []
    llm_provider.generate.assert_not_called()


def test_unanswerable_question_with_irrelevant_retrieved_chunks_behavior(
    eval_corpus_env: EvalEnvironment,
):
    """Verify current ChatService behavior when Retriever returns unrelated chunks.

    Because Qdrant cosine search returns nearest neighbors without a score cutoff
    and ContextBuilder formats all non-empty chunks, deterministic no-context
    fallback does NOT trigger here. Instead, ChatService relies on the LLM prompt
    to abstain, while returned citations remain strictly bounded to retrieved chunks.
    """
    dataset = load_eval_dataset()
    unanswerable_q = next(
        q for q in dataset["questions"] if not q["answerable"]
    )

    # Capture retrieved chunks directly for verification without changing ChatService
    retrieved_chunks = eval_corpus_env.retriever.retrieve(
        query=unanswerable_q["question"],
        user_id=eval_corpus_env.user_id,
        notebook_id=eval_corpus_env.notebook_id,
        top_k=5,
    )
    assert len(retrieved_chunks) > 0

    llm_provider = Mock()
    llm_provider.generate.return_value = (
        "The supplied notebook context does not contain information to answer this question."
    )

    service = ChatService(
        retriever=eval_corpus_env.retriever,
        context_builder=ContextBuilder(),
        llm_provider=llm_provider,
    )

    result = service.answer(
        question=unanswerable_q["question"],
        user_id=eval_corpus_env.user_id,
        notebook_id=eval_corpus_env.notebook_id,
        top_k=5,
    )

    # Existing behavior: LLM is invoked because non-empty irrelevant context was built
    llm_provider.generate.assert_called_once()
    assert "does not contain information" in result["answer"]

    # Every returned source metadata entry must still come strictly from retrieved chunks
    validation = validate_citations(result["sources"], retrieved_chunks)
    assert validation["is_valid"] is True
    assert validation["invalid_count"] == 0


def test_calibrated_threshold_retrieves_relevant_and_abstains_off_topic(
    eval_corpus_env: EvalEnvironment,
):
    """Calibrated 0.30 noise floor keeps answerable queries and filters off-topic noise."""
    from app.core.config import settings

    # Relevant query passes configured threshold
    relevant_chunks = eval_corpus_env.retriever.retrieve(
        query="What is the default MemTable size threshold in NebulaDB?",
        user_id=eval_corpus_env.user_id,
        notebook_id=eval_corpus_env.notebook_id,
        top_k=5,
    )
    assert len(relevant_chunks) >= 1
    if settings.RETRIEVAL_SCORE_THRESHOLD is not None:
        assert all(c["score"] >= settings.RETRIEVAL_SCORE_THRESHOLD for c in relevant_chunks)

    # Completely off-topic query falls below 0.30 -> empty retrieval -> deterministic abstention
    llm_provider = Mock()
    service = ChatService(
        retriever=eval_corpus_env.retriever,
        context_builder=ContextBuilder(),
        llm_provider=llm_provider,
    )
    off_topic_result = service.answer(
        question="What is a classic recipe for chocolate chip cookies with brown butter?",
        user_id=eval_corpus_env.user_id,
        notebook_id=eval_corpus_env.notebook_id,
        top_k=5,
    )
    assert off_topic_result["sources"] == []
    assert "couldn't find relevant information" in off_topic_result["answer"]
    llm_provider.generate.assert_not_called()
