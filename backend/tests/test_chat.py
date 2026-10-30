
from unittest.mock import Mock

from app.api.routes import chat as chat_route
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
    context_builder.build_context.assert_not_called()
    llm_provider.generate.assert_not_called()