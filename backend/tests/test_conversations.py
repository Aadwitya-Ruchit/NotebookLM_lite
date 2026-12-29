from datetime import datetime, timezone
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.api.routes import chat as chat_route
from app.core.exceptions import LLMTimeoutError
from app.models.conversation import Conversation
from app.models.message import Message
from app.rag.context_builder import ContextBuilder
from app.repo.conversation_repo import ConversationRepository
from app.repo.message_repo import MessageRepository, validate_role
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


def create_notebook(client, token: str, title: str = "Chat Notebook") -> str:
    response = client.post(
        "/api/v1/notebooks",
        headers={"Authorization": f"Bearer {token}"},
        json={"title": title},
    )
    assert response.status_code == 201
    return response.json()["id"]


def test_chat_creates_conversation_and_persists_messages_and_citations(
    client, db, monkeypatch
):
    token = register_and_login(client, "conv_user1@example.com")
    notebook_id = create_notebook(client, token)

    retriever = Mock()
    retriever.retrieve.return_value = [
        {
            "text": "Python is a modern language.",
            "score": 0.95,
            "metadata": {
                "source_id": "src-100",
                "filename": "python_guide.pdf",
                "page": 1,
            },
        }
    ]

    context_builder = Mock()
    context_builder.build_context_with_ledger.return_value = (
        ContextBuilder().build_context_with_ledger(retriever.retrieve.return_value)
    )

    llm_provider = Mock()
    llm_provider.generate.return_value = (
        "Python is a great programming language. [Source: python_guide.pdf | Page: 1]"
    )

    chat_service = ChatService(
        retriever=retriever,
        context_builder=context_builder,
        llm_provider=llm_provider,
    )

    monkeypatch.setattr(chat_route, "ChatService", lambda: chat_service)

    response = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "What is Python?"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["answer"] == "Python is a great programming language. [Source: python_guide.pdf | Page: 1]"
    assert "conversation_id" in data
    conversation_id = UUID(data["conversation_id"])

    # Verify conversation exists in DB
    conv = db.scalar(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    assert conv is not None
    assert str(conv.notebook_id) == notebook_id

    # Verify messages persisted with citations
    messages = list(
        db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.asc())
        ).all()
    )

    assert len(messages) == 2
    assert messages[0].role == "user"
    assert messages[0].content == "What is Python?"
    assert messages[0].citations == []

    assert messages[1].role == "assistant"
    assert messages[1].content == "Python is a great programming language. [Source: python_guide.pdf | Page: 1]"
    assert len(messages[1].citations) == 1
    assert messages[1].citations[0]["filename"] == "python_guide.pdf"
    assert messages[1].citations[0]["page"] == 1


def test_chat_with_existing_conversation_persists_follow_up(
    client, db, monkeypatch
):
    token = register_and_login(client, "conv_user2@example.com")
    notebook_id = create_notebook(client, token)

    retriever = Mock()
    retriever.retrieve.return_value = [
        {
            "text": "Chunk text.",
            "score": 0.9,
            "metadata": {"source_id": "src-1", "filename": "doc.pdf", "page": 1},
        }
    ]

    context_builder = Mock()
    context_builder.build_context_with_ledger.return_value = (
        ContextBuilder().build_context_with_ledger(retriever.retrieve.return_value)
    )

    llm_provider = Mock()
    llm_provider.generate.return_value = "First response. [Source: doc.pdf | Page: 1]"

    chat_service = ChatService(
        retriever=retriever,
        context_builder=context_builder,
        llm_provider=llm_provider,
    )
    monkeypatch.setattr(chat_route, "ChatService", lambda: chat_service)

    # First turn
    resp1 = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "First query"},
    )
    assert resp1.status_code == 200
    conv_id = resp1.json()["conversation_id"]

    # Second turn with conversation_id
    llm_provider.generate.return_value = "Second response. [Source: doc.pdf | Page: 1]"
    resp2 = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Second query", "conversation_id": conv_id},
    )
    assert resp2.status_code == 200
    assert resp2.json()["conversation_id"] == conv_id

    # Verify conversation history passed to LLM
    kwargs = llm_provider.generate.call_args.kwargs
    passed_history = kwargs["history"]
    assert len(passed_history) == 2
    assert passed_history[0] == {"role": "user", "content": "First query"}
    assert passed_history[1] == {"role": "assistant", "content": "First response. [Source: doc.pdf | Page: 1]"}

    # Verify 4 messages in DB
    messages_resp = client.get(
        f"/api/v1/conversations/{conv_id}/messages",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert messages_resp.status_code == 200
    msgs = messages_resp.json()
    assert len(msgs) == 4
    assert [m["content"] for m in msgs] == [
        "First query",
        "First response. [Source: doc.pdf | Page: 1]",
        "Second query",
        "Second response. [Source: doc.pdf | Page: 1]",
    ]


def test_chat_bounds_history_to_six_messages(client, db, monkeypatch):
    token = register_and_login(client, "conv_user3@example.com")
    notebook_id = create_notebook(client, token)

    # Pre-populate 8 messages in a conversation (4 turns)
    conv_id = uuid4()
    notebook_uuid = UUID(notebook_id)
    user_id = db.scalar(
        select(Conversation.user_id)
        .where(Conversation.notebook_id == notebook_uuid)
    )
    if not user_id:
        from app.models.notebooks import Notebook

        nb = db.scalar(select(Notebook).where(Notebook.id == notebook_uuid))
        user_id = nb.user_id

    conv = ConversationRepository.create(
        db=db,
        notebook_id=notebook_uuid,
        user_id=user_id,
        title="Bounded history test",
    )

    for i in range(1, 9):
        role = "user" if i % 2 == 1 else "assistant"
        MessageRepository.create(
            db=db,
            conversation_id=conv.id,
            role=role,
            content=f"Message {i}",
        )

    retriever = Mock()
    retriever.retrieve.return_value = [
        {"text": "Turn 5 response text.", "score": 0.8, "metadata": {"source_id": "s1", "filename": "f.pdf", "page": 1}}
    ]
    context_builder = Mock()
    context_builder.build_context_with_ledger.return_value = (
        ContextBuilder().build_context_with_ledger(retriever.retrieve.return_value)
    )
    llm_provider = Mock()
    llm_provider.generate.return_value = "Turn 5 response. [Source: f.pdf | Page: 1]"

    chat_service = ChatService(
        retriever=retriever,
        context_builder=context_builder,
        llm_provider=llm_provider,
    )
    monkeypatch.setattr(chat_route, "ChatService", lambda: chat_service)

    response = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Turn 5 query", "conversation_id": str(conv.id)},
    )
    assert response.status_code == 200

    kwargs = llm_provider.generate.call_args.kwargs
    passed_history = kwargs["history"]
    # Bounded to exactly 6 messages (messages 3 through 8) in chronological order
    assert len(passed_history) == 6
    assert [m["content"] for m in passed_history] == [
        "Message 3",
        "Message 4",
        "Message 5",
        "Message 6",
        "Message 7",
        "Message 8",
    ]


def test_fallback_response_persisted_in_database(client, db, monkeypatch):
    token = register_and_login(client, "conv_user4@example.com")
    notebook_id = create_notebook(client, token)

    retriever = Mock()
    retriever.retrieve.return_value = []

    chat_service = ChatService(
        retriever=retriever,
        context_builder=Mock(),
        llm_provider=Mock(),
    )
    monkeypatch.setattr(chat_route, "ChatService", lambda: chat_service)

    response = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Non-existent topic"},
    )
    assert response.status_code == 200
    conv_id = UUID(response.json()["conversation_id"])

    # Fallback response must be persisted with citations=[]
    messages = list(
        db.scalars(
            select(Message)
            .where(Message.conversation_id == conv_id)
            .order_by(Message.created_at.asc())
        ).all()
    )
    assert len(messages) == 2
    assert messages[0].role == "user"
    assert messages[0].content == "Non-existent topic"
    assert messages[1].role == "assistant"
    assert "couldn't find relevant information" in messages[1].content
    assert messages[1].citations == []


def test_user_cannot_chat_or_access_another_users_conversation(
    client, monkeypatch
):
    token_a = register_and_login(client, "user_a@example.com")
    token_b = register_and_login(client, "user_b@example.com")

    nb_a = create_notebook(client, token_a)
    nb_b = create_notebook(client, token_b)

    retriever = Mock()
    retriever.retrieve.return_value = []
    chat_service = ChatService(
        retriever=retriever,
        context_builder=Mock(),
        llm_provider=Mock(),
    )
    monkeypatch.setattr(chat_route, "ChatService", lambda: chat_service)

    # User A creates a conversation
    resp_a = client.post(
        f"/api/v1/notebooks/{nb_a}/chat",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"message": "User A question"},
    )
    conv_a = resp_a.json()["conversation_id"]

    # User B attempts to chat using User A's conversation_id in User B's notebook
    resp_b_chat = client.post(
        f"/api/v1/notebooks/{nb_b}/chat",
        headers={"Authorization": f"Bearer {token_b}"},
        json={"message": "Injected chat", "conversation_id": conv_a},
    )
    assert resp_b_chat.status_code == 404

    # User B attempts to get messages of User A's conversation
    resp_b_msgs = client.get(
        f"/api/v1/conversations/{conv_a}/messages",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp_b_msgs.status_code == 404

    # User B attempts to delete User A's conversation
    resp_b_del = client.delete(
        f"/api/v1/conversations/{conv_a}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp_b_del.status_code == 404


def test_conversation_isolated_to_notebook(client, monkeypatch):
    token = register_and_login(client, "user_isolated@example.com")

    nb_1 = create_notebook(client, token, title="NB 1")
    nb_2 = create_notebook(client, token, title="NB 2")

    retriever = Mock()
    retriever.retrieve.return_value = []
    chat_service = ChatService(
        retriever=retriever,
        context_builder=Mock(),
        llm_provider=Mock(),
    )
    monkeypatch.setattr(chat_route, "ChatService", lambda: chat_service)

    # Create conversation in Notebook 1
    resp1 = client.post(
        f"/api/v1/notebooks/{nb_1}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Hello in NB 1"},
    )
    conv_id = resp1.json()["conversation_id"]

    # Try to use conversation from Notebook 1 in Notebook 2
    resp2 = client.post(
        f"/api/v1/notebooks/{nb_2}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Cross-notebook attempt", "conversation_id": conv_id},
    )
    assert resp2.status_code == 404


def test_list_conversations_and_messages_endpoints(client, monkeypatch):
    token = register_and_login(client, "listing_user@example.com")
    notebook_id = create_notebook(client, token)

    retriever = Mock()
    retriever.retrieve.return_value = []
    chat_service = ChatService(
        retriever=retriever,
        context_builder=Mock(),
        llm_provider=Mock(),
    )
    monkeypatch.setattr(chat_route, "ChatService", lambda: chat_service)

    # Create 2 conversations
    resp1 = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Conv 1"},
    )
    conv1_id = resp1.json()["conversation_id"]

    resp2 = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Conv 2"},
    )
    conv2_id = resp2.json()["conversation_id"]

    # List conversations for the notebook
    list_resp = client.get(
        f"/api/v1/notebooks/{notebook_id}/conversations",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert list_resp.status_code == 200
    conv_list = list_resp.json()
    assert len(conv_list) == 2
    listed_ids = {c["id"] for c in conv_list}
    assert conv1_id in listed_ids
    assert conv2_id in listed_ids

    # List messages for conv1
    msgs_resp = client.get(
        f"/api/v1/conversations/{conv1_id}/messages",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert msgs_resp.status_code == 200
    msgs = msgs_resp.json()
    assert len(msgs) == 2
    assert msgs[0]["role"] == "user"
    assert msgs[0]["content"] == "Conv 1"


def test_delete_conversation_cascades_to_messages(client, db, monkeypatch):
    token = register_and_login(client, "delete_conv@example.com")
    notebook_id = create_notebook(client, token)

    retriever = Mock()
    retriever.retrieve.return_value = []
    chat_service = ChatService(
        retriever=retriever,
        context_builder=Mock(),
        llm_provider=Mock(),
    )
    monkeypatch.setattr(chat_route, "ChatService", lambda: chat_service)

    resp = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Message to be deleted"},
    )
    conv_id = UUID(resp.json()["conversation_id"])

    # Verify messages exist before deletion
    assert len(db.scalars(select(Message).where(Message.conversation_id == conv_id)).all()) == 2

    # Delete conversation
    del_resp = client.delete(
        f"/api/v1/conversations/{conv_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert del_resp.status_code == 204

    # Verify conversation is gone
    assert db.scalar(select(Conversation).where(Conversation.id == conv_id)) is None

    # Verify messages are gone (cascaded)
    assert len(db.scalars(select(Message).where(Message.conversation_id == conv_id)).all()) == 0


def test_delete_notebook_cascades_to_conversations_and_messages(client, db, monkeypatch):
    token = register_and_login(client, "delete_nb_conv@example.com")
    notebook_id = create_notebook(client, token)

    retriever = Mock()
    retriever.retrieve.return_value = []
    chat_service = ChatService(
        retriever=retriever,
        context_builder=Mock(),
        llm_provider=Mock(),
    )
    monkeypatch.setattr(chat_route, "ChatService", lambda: chat_service)

    resp = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Notebook cascade message"},
    )
    conv_id = UUID(resp.json()["conversation_id"])

    # Delete the notebook
    del_resp = client.delete(
        f"/api/v1/notebooks/{notebook_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert del_resp.status_code == 204

    # Conversations and messages should be deleted
    assert db.scalar(select(Conversation).where(Conversation.id == conv_id)) is None
    assert len(db.scalars(select(Message).where(Message.conversation_id == conv_id)).all()) == 0


def test_llm_failure_does_not_persist_misleading_message(client, db, monkeypatch):
    token = register_and_login(client, "llm_fail@example.com")
    notebook_id = create_notebook(client, token)

    retriever = Mock()
    retriever.retrieve.return_value = [
        {"text": "Text", "score": 0.9, "metadata": {"source_id": "s1", "filename": "f.pdf", "page": 1}}
    ]

    llm_provider = Mock()
    llm_provider.generate.side_effect = LLMTimeoutError("LLM timed out")

    chat_service = ChatService(
        retriever=retriever,
        context_builder=Mock(
            build_context_with_ledger=Mock(
                return_value=ContextBuilder().build_context_with_ledger(
                    retriever.retrieve.return_value
                )
            )
        ),
        llm_provider=llm_provider,
    )
    monkeypatch.setattr(chat_route, "ChatService", lambda: chat_service)

    with pytest.raises(LLMTimeoutError):
        client.post(
            f"/api/v1/notebooks/{notebook_id}/chat",
            headers={"Authorization": f"Bearer {token}"},
            json={"message": "Will fail"},
        )

    # Verify no assistant message was persisted
    assistant_msgs = list(
        db.scalars(
            select(Message).where(Message.role == "assistant")
        ).all()
    )
    assert len(assistant_msgs) == 0


def test_message_role_validation(db):
    conv_id = uuid4()
    with pytest.raises(ValueError, match="Invalid message role"):
        validate_role("unauthorized_role")

    with pytest.raises(ValueError, match="Invalid message role"):
        MessageRepository.create(
            db=db,
            conversation_id=conv_id,
            role="admin",
            content="Hello",
        )

    with pytest.raises(ValueError, match="Message content must not be empty"):
        MessageRepository.create(
            db=db,
            conversation_id=conv_id,
            role="user",
            content="   ",
        )


def test_list_by_conversation_role_tie_breaker_for_identical_timestamps(client, db):
    from app.models.notebooks import Notebook

    token = register_and_login(client, "tiebreak@example.com")
    notebook_id = UUID(create_notebook(client, token))
    user_id = db.scalar(select(Notebook.user_id).where(Notebook.id == notebook_id))

    conv = ConversationRepository.create(
        db=db,
        notebook_id=notebook_id,
        user_id=user_id,
        title="Tie-breaker test",
    )

    same_ts = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    # User UUID intentionally sorts after assistant UUID to prove role tie-breaker wins.
    assistant_msg = Message(
        id=UUID("00000000-0000-0000-0000-000000000001"),
        conversation_id=conv.id,
        role="assistant",
        content="Assistant reply",
        citations=[],
        created_at=same_ts,
    )
    user_msg = Message(
        id=UUID("ffffffff-ffff-ffff-ffff-ffffffffffff"),
        conversation_id=conv.id,
        role="user",
        content="User question",
        citations=[],
        created_at=same_ts,
    )
    db.add_all([assistant_msg, user_msg])
    db.commit()

    unbounded = MessageRepository.list_by_conversation(
        db=db, conversation_id=conv.id, user_id=user_id
    )
    assert [m.role for m in unbounded] == ["user", "assistant"]

    bounded_two = MessageRepository.list_by_conversation(
        db=db, conversation_id=conv.id, user_id=user_id, limit=2
    )
    assert [m.role for m in bounded_two] == ["user", "assistant"]

    bounded_one = MessageRepository.list_by_conversation(
        db=db, conversation_id=conv.id, user_id=user_id, limit=1
    )
    assert [m.role for m in bounded_one] == ["assistant"]


def test_failed_citation_validation_persists_safe_fallback_and_empty_citations(
    client, db, monkeypatch
):
    from app.services.chat_service import CITATION_VALIDATION_FALLBACK_MESSAGE

    token = register_and_login(client, "cit_fail_conv@example.com")
    notebook_id = create_notebook(client, token)

    retriever = Mock()
    retriever.retrieve.return_value = [
        {
            "text": "NovaTree uses a two-tier LSM-tree layout.",
            "score": 0.91,
            "metadata": {"source_id": "s1", "filename": "nebula.pdf", "page": 1},
        },
        {
            "text": "Rust focuses on memory safety.",
            "score": 0.82,
            "metadata": {"source_id": "s2", "filename": "rust.pdf", "page": 2},
        },
    ]
    context_builder = Mock()
    context_builder.build_context_with_ledger.return_value = (
        ContextBuilder().build_context_with_ledger(retriever.retrieve.return_value)
    )
    bad_answer = (
        "NovaTree uses a two-tier LSM-tree layout. [Source: nebula.pdf | Page: 1] "
        "Quantum routers hit 9000 petabits in Berlin. [Source: rust.pdf | Page: 2]"
    )
    llm_provider = Mock()
    llm_provider.generate.side_effect = [bad_answer, bad_answer]

    chat_service = ChatService(
        retriever=retriever,
        context_builder=context_builder,
        llm_provider=llm_provider,
    )
    monkeypatch.setattr(chat_route, "ChatService", lambda: chat_service)

    response = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Tell me about NovaTree and routers."},
    )
    assert response.status_code == 200
    data = response.json()
    assert llm_provider.generate.call_count == 2
    assert data["answer"] == CITATION_VALIDATION_FALLBACK_MESSAGE
    assert data["sources"] == []

    conv_id = UUID(data["conversation_id"])
    assistant_msgs = list(
        db.scalars(
            select(Message)
            .where(Message.conversation_id == conv_id, Message.role == "assistant")
        ).all()
    )
    assert len(assistant_msgs) == 1
    assert assistant_msgs[0].content == CITATION_VALIDATION_FALLBACK_MESSAGE
    assert assistant_msgs[0].citations == []
    assert "9000" not in assistant_msgs[0].content
