
from unittest.mock import Mock

from app.api.routes import chat as chat_route
from app.rag.context_builder import ContextBuilder
from app.services.chat_service import ChatService


def register_and_login(client, email: str) -> str:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "password123",
        },
    )

    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": "password123",
        },
    )

    assert response.status_code == 200
    return response.json()["access_token"]


def create_notebook(client, token: str) -> str:
    response = client.post(
        "/api/v1/notebooks",
        headers={"Authorization": f"Bearer {token}"},
        json={"title": "Chat Test Notebook"},
    )

    assert response.status_code == 201
    return response.json()["id"]


def test_chat_with_own_notebook_returns_answer_and_sources(
    client, monkeypatch
):
    token = register_and_login(client, "chat_user@example.com")
    notebook_id = create_notebook(client, token)

    fake_service = Mock()
    fake_service.answer.return_value = {
        "answer": "Python is a programming language.",
        "sources": [
            {
                "source_id": "source-123",
                "filename": "python.pdf",
                "page": 2,
                "score": 0.95,
            }
        ],
    }

    monkeypatch.setattr(
        chat_route,
        "ChatService",
        lambda: fake_service,
    )

    response = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "What is Python?"},
    )

    assert response.status_code == 200

    data = response.json()
    assert data["answer"] == "Python is a programming language."
    assert len(data["sources"]) == 1
    assert data["sources"][0]["filename"] == "python.pdf"
    assert data["sources"][0]["page"] == 2

    fake_service.answer.assert_called_once()


def test_user_cannot_chat_with_another_users_notebook(
    client, monkeypatch
):
    token_a = register_and_login(client, "chat_a@example.com")
    token_b = register_and_login(client, "chat_b@example.com")

    notebook_b_id = create_notebook(client, token_b)

    fake_service = Mock()

    monkeypatch.setattr(
        chat_route,
        "ChatService",
        lambda: fake_service,
    )

    response = client.post(
        f"/api/v1/notebooks/{notebook_b_id}/chat",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"message": "Show me the notebook contents."},
    )

    assert response.status_code == 404
    fake_service.answer.assert_not_called()


def test_chat_requires_authentication(client):
    response = client.post(
        "/api/v1/notebooks/00000000-0000-0000-0000-000000000001/chat",
        json={"message": "What is Python?"},
    )

    assert response.status_code == 401


def test_chat_rejects_empty_message(client):
    token = register_and_login(client, "empty_chat@example.com")
    notebook_id = create_notebook(client, token)

    response = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": ""},
    )

    assert response.status_code == 422


def test_chat_rejects_whitespace_only_message(client):
    token = register_and_login(client, "whitespace_chat@example.com")
    notebook_id = create_notebook(client, token)

    response = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "   "},
    )

    assert response.status_code == 422


def test_chat_returns_fallback_without_calling_llm(
    client, monkeypatch
):
    token = register_and_login(client, "fallback_chat@example.com")
    notebook_id = create_notebook(client, token)

    retriever = Mock()
    retriever.retrieve.return_value = []

    context_builder = Mock()
    llm_provider = Mock()

    service = ChatService(
        retriever=retriever,
        context_builder=context_builder,
        llm_provider=llm_provider,
    )

    monkeypatch.setattr(
        chat_route,
        "ChatService",
        lambda: service,
    )

    response = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "What is Python?"},
    )

    assert response.status_code == 200

    data = response.json()
    assert data["sources"] == []
    assert "couldn't find relevant information" in data["answer"]

    retriever.retrieve.assert_called_once()
    context_builder.build_context_with_ledger.assert_not_called()
    llm_provider.generate.assert_not_called()


def test_chat_conversational_and_notebook_history_flow(client, monkeypatch):
    token = register_and_login(client, "routing_flow@example.com")
    notebook_id = create_notebook(client, token)

    retriever = Mock()
    retriever.retrieve.return_value = [
        {
            "text": "NebulaDB uses a 128 MB MemTable threshold.",
            "score": 0.94,
            "metadata": {
                "source_id": "src-nebula",
                "filename": "nebuladb.pdf",
                "page": 1,
            },
        }
    ]
    context_builder = Mock()
    context_builder.build_context_with_ledger.return_value = (
        ContextBuilder().build_context_with_ledger(retriever.retrieve.return_value)
    )
    llm_provider = Mock()
    llm_provider.generate.side_effect = [
        "I am your notebook assistant.",
        "Hello! Doing great.",
        "NebulaDB uses a 128 MB MemTable threshold. [Source: nebuladb.pdf | Page: 1]",
    ]

    service = ChatService(
        retriever=retriever,
        context_builder=context_builder,
        llm_provider=llm_provider,
    )
    monkeypatch.setattr(chat_route, "ChatService", lambda: service)

    # 1. Conversational identity ("Who are you?") without retrieval
    resp1 = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Who are you?"},
    )
    assert resp1.status_code == 200
    d1 = resp1.json()
    assert d1["answer"] == "I am your notebook assistant."
    assert d1["sources"] == []
    conv_id = d1["conversation_id"]
    assert conv_id is not None
    retriever.retrieve.assert_not_called()

    # 2. Conversational greeting ("Hello, how are you?") with conversation history
    resp2 = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Hello, how are you?", "conversation_id": conv_id},
    )
    assert resp2.status_code == 200
    d2 = resp2.json()
    assert d2["answer"] == "Hello! Doing great."
    assert d2["sources"] == []
    assert d2["conversation_id"] == conv_id
    retriever.retrieve.assert_not_called()

    # 3. Notebook-related question in same conversation retrieves & cites PDF, receives history
    resp3 = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "message": "What is the MemTable threshold in nebuladb.pdf?",
            "conversation_id": conv_id,
        },
    )
    assert resp3.status_code == 200
    d3 = resp3.json()
    assert "[Source: nebuladb.pdf | Page: 1]" in d3["answer"]
    assert len(d3["sources"]) == 1
    assert d3["sources"][0]["filename"] == "nebuladb.pdf"
    assert d3["sources"][0]["page"] == 1
    retriever.retrieve.assert_called_once()

    third_call_history = llm_provider.generate.call_args_list[2].kwargs["history"]
    assert len(third_call_history) == 4
    assert third_call_history[0] == {"role": "user", "content": "Who are you?"}
    assert third_call_history[1] == {"role": "assistant", "content": "I am your notebook assistant."}
    assert third_call_history[2] == {"role": "user", "content": "Hello, how are you?"}
    assert third_call_history[3] == {"role": "assistant", "content": "Hello! Doing great."}