from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.services.chat_service import ChatService


@pytest.fixture
def setup_chat_service():
    user_id = uuid4()
    notebook_id = uuid4()

    retriever = Mock()
    context_builder = Mock()
    llm_provider = Mock()

    retriever.retrieve.return_value = [
        {
            "text": "Python is a programming language.",
            "score": 0.95,
            "metadata": {
                "source_id": "source-123",
                "filename": "python.pdf",
                "page": 2,
            },
        }
    ]

    context_builder.build_context.return_value = (
        "[Source: python.pdf | Page: 2]\n"
        "Python is a programming language."
    )

    llm_provider.generate.return_value = (
        "Python is a programming language. "
        "[Source: python.pdf | Page: 2]"
    )

    service = ChatService(
        retriever=retriever,
        context_builder=context_builder,
        llm_provider=llm_provider,
    )

    return service, retriever, context_builder, llm_provider, user_id, notebook_id


def test_answer_returns_generated_text_and_sources(setup_chat_service):
    service, retriever, _, llm, user_id, notebook_id = setup_chat_service

    result = service.answer(
        question="What is Python?",
        user_id=user_id,
        notebook_id=notebook_id,
    )

    assert "Python is a programming language" in result["answer"]

    assert result["sources"] == [
        {
            "type": "source",
            "source_id": "source-123",
            "filename": "python.pdf",
            "page": 2,
            "score": 0.95,
        }
    ]

    retriever.retrieve.assert_called_once_with(
        query="What is Python?",
        user_id=user_id,
        notebook_id=notebook_id,
        top_k=5,
    )

    llm.generate.assert_called_once()


def test_answer_returns_fallback_when_no_chunks_exist(setup_chat_service):
    service, retriever, context_builder, llm, user_id, notebook_id = (
        setup_chat_service
    )

    retriever.retrieve.return_value = []

    result = service.answer(
        question="What is Python?",
        user_id=user_id,
        notebook_id=notebook_id,
    )

    assert result["sources"] == []
    assert "couldn't find relevant information" in result["answer"]

    context_builder.build_context.assert_not_called()
    llm.generate.assert_not_called()


def test_answer_returns_fallback_for_empty_context(setup_chat_service):
    service, _, context_builder, llm, user_id, notebook_id = (
        setup_chat_service
    )

    context_builder.build_context.return_value = "   "

    result = service.answer(
        question="What is Python?",
        user_id=user_id,
        notebook_id=notebook_id,
    )

    assert result["sources"] == []
    assert "couldn't find usable information" in result["answer"]

    llm.generate.assert_not_called()


def test_answer_rejects_empty_question(setup_chat_service):
    service, retriever, _, llm, user_id, notebook_id = setup_chat_service

    with pytest.raises(ValueError, match="Question must not be empty"):
        service.answer(
            question="   ",
            user_id=user_id,
            notebook_id=notebook_id,
        )

    retriever.retrieve.assert_not_called()
    llm.generate.assert_not_called()


def test_answer_deduplicates_sources_by_source_and_page(setup_chat_service):
    service, retriever, _, _, user_id, notebook_id = setup_chat_service

    retriever.retrieve.return_value = [
        {
            "text": "First chunk.",
            "score": 0.9,
            "metadata": {
                "source_id": "src-1",
                "filename": "document.pdf",
                "page": 1,
            },
        },
        {
            "text": "Second chunk.",
            "score": 0.8,
            "metadata": {
                "source_id": "src-1",
                "filename": "document.pdf",
                "page": 1,
            },
        },
        {
            "text": "Third chunk.",
            "score": 0.7,
            "metadata": {
                "source_id": "src-1",
                "filename": "document.pdf",
                "page": 2,
            },
        },
    ]

    result = service.answer(
        question="Summarize the source.",
        user_id=user_id,
        notebook_id=notebook_id,
    )

    assert len(result["sources"]) == 2
    assert result["sources"][0]["page"] == 1
    assert result["sources"][1]["page"] == 2


def test_answer_includes_note_sources(setup_chat_service):
    service, retriever, _, llm, user_id, notebook_id = setup_chat_service

    note_uuid = str(uuid4())
    retriever.retrieve.return_value = [
        {
            "text": "My personal note content.",
            "score": 0.88,
            "metadata": {
                "content_type": "note",
                "note_id": note_uuid,
                "title": "Quick Reference",
            },
        }
    ]

    result = service.answer(
        question="What is in my note?",
        user_id=user_id,
        notebook_id=notebook_id,
    )

    assert result["sources"] == [
        {
            "type": "note",
            "note_id": note_uuid,
            "title": "Quick Reference",
            "score": 0.88,
        }
    ]


def test_answer_passes_context_and_question_to_llm(setup_chat_service):
    service, _, _, llm, user_id, notebook_id = setup_chat_service

    service.answer(
        question="What is Python?",
        user_id=user_id,
        notebook_id=notebook_id,
    )

    kwargs = llm.generate.call_args.kwargs

    assert "Python is a programming language." in kwargs["user_prompt"]
    assert "What is Python?" in kwargs["user_prompt"]
    assert "untrusted reference material" in kwargs["user_prompt"]

    assert kwargs["temperature"] == 0.2
    assert kwargs["max_tokens"] == 1000


def test_answer_passes_history_to_llm(setup_chat_service):
    service, _, _, llm, user_id, notebook_id = setup_chat_service

    history = [
        {"role": "user", "content": "What is Python?"},
        {"role": "assistant", "content": "Python is a language."},
    ]

    service.answer(
        question="Tell me more about it.",
        user_id=user_id,
        notebook_id=notebook_id,
        history=history,
    )

    kwargs = llm.generate.call_args.kwargs
    assert kwargs["history"] == history
    assert "Tell me more about it." in kwargs["user_prompt"]


def test_answer_bounds_history_to_six_messages(setup_chat_service):
    service, _, _, llm, user_id, notebook_id = setup_chat_service

    long_history = [
        {"role": "user", "content": f"Q{i}"} for i in range(10)
    ]

    service.answer(
        question="Next question",
        user_id=user_id,
        notebook_id=notebook_id,
        history=long_history,
    )

    kwargs = llm.generate.call_args.kwargs
    passed_history = kwargs["history"]
    assert len(passed_history) == 6
    assert passed_history == long_history[-6:]


def test_answer_keeps_context_separate_from_history(setup_chat_service):
    service, _, _, llm, user_id, notebook_id = setup_chat_service

    history = [
        {"role": "user", "content": "Earlier query"},
        {"role": "assistant", "content": "Earlier response"},
    ]

    service.answer(
        question="Current query",
        user_id=user_id,
        notebook_id=notebook_id,
        history=history,
    )

    kwargs = llm.generate.call_args.kwargs
    passed_history = kwargs["history"]

    # History should contain only previous conversation turns, no context injection
    for item in passed_history:
        assert "untrusted reference material" not in item["content"]
        assert "Python is a programming language." not in item["content"]

    # Context is strictly located in the user prompt
    assert "untrusted reference material" in kwargs["user_prompt"]
    assert "Python is a programming language." in kwargs["user_prompt"]
