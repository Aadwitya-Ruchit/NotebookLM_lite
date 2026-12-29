import asyncio
import json
import logging
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

import pytest
from app.core.correlation import (
    CorrelationIdMiddleware,
    RequestIdFilter,
    endpoint_var,
    get_endpoint,
    get_request_id,
    request_id_var,
)
from app.core.exceptions import global_exception_handler
from app.core.logger import JSONFormatter, RESERVED_FIELDS, log_event
from app.llm.openai_compatible import OpenAICompatibleProvider
from app.rag.context_builder import ContextBuilder
from app.rag.evidence_ledger import EvidenceLedger
from app.rag.retriever import Retriever
from app.services.chat_service import ChatService
from fastapi import FastAPI, HTTPException
from starlette.requests import Request
from starlette.testclient import TestClient


@pytest.fixture(autouse=True)
def clean_context():
    assert get_request_id() is None
    yield
    assert get_request_id() is None


def test_json_formatter_produces_structured_fields():
    formatter = JSONFormatter()
    record = logging.LogRecord(
        name="test_logger",
        level=logging.INFO,
        pathname="test.py",
        lineno=10,
        msg="Test message",
        args=(),
        exc_info=None,
    )
    record.request_id = "req-123"

    formatted = formatter.format(record)
    data = json.loads(formatted)

    assert "timestamp" in data
    assert data["level"] == "INFO"
    assert data["logger"] == "test_logger"
    assert data["message"] == "Test message"
    assert data["request_id"] == "req-123"


def test_request_id_propagates_into_rag_logs(caplog):
    test_logger = logging.getLogger("test_rag_correlate")
    token = request_id_var.set("trace-correlation-id-999")

    try:
        with caplog.at_level(logging.INFO):
            log_event(
                test_logger,
                event="test_event",
                status="completed",
                notebook_id="nb-123",
                metadata={"test_key": "val"},
            )
    finally:
        request_id_var.reset(token)

    assert len(caplog.records) == 1
    log_data = json.loads(caplog.records[0].message)
    assert log_data["request_id"] == "trace-correlation-id-999"
    assert log_data["event"] == "test_event"
    assert log_data["status"] == "completed"
    assert log_data["notebook_id"] == "nb-123"


def test_retriever_logs_embedding_and_search_durations_separately(caplog):
    embedding_mock = Mock()
    embedding_mock.embed_query.return_value = [0.1] * 384

    scored_point = SimpleNamespace(
        id="pt-1",
        score=0.88,
        payload={"text": "Retrieved chunk text.", "source_id": "src-1", "page": 2},
    )
    vector_store_mock = Mock()
    vector_store_mock.search.return_value = [scored_point]

    retriever = Retriever(
        embedding_service=embedding_mock,
        vector_store=vector_store_mock,
    )

    notebook_id = uuid4()
    with caplog.at_level(logging.INFO):
        chunks = retriever.retrieve(
            query="test query",
            user_id=uuid4(),
            notebook_id=notebook_id,
            top_k=3,
        )

    assert len(chunks) == 1

    events = [json.loads(r.message) for r in caplog.records if r.name == "app.rag.retriever"]
    event_names = [e["event"] for e in events]

    assert "query_embedding" in event_names
    assert "vector_search" in event_names

    embed_completed = [e for e in events if e["event"] == "query_embedding" and e["status"] == "completed"][0]
    assert "duration_ms" in embed_completed
    assert embed_completed["duration_ms"] is not None
    assert embed_completed["notebook_id"] == str(notebook_id)

    search_completed = [e for e in events if e["event"] == "vector_search" and e["status"] == "completed"][0]
    assert "duration_ms" in search_completed
    assert search_completed["top_k"] == 3
    assert search_completed["retrieved_count"] == 1
    assert len(search_completed["chunks"]) == 1
    assert search_completed["chunks"][0]["source_id"] == "src-1"
    assert search_completed["chunks"][0]["page"] == 2
    assert search_completed["chunks"][0]["score"] == 0.88


def test_context_builder_logs_size_and_estimated_tokens(caplog):
    builder = ContextBuilder(max_tokens=2500)
    chunks = [
        {
            "text": "Machine learning architectures.",
            "score": 0.95,
            "metadata": {"source_id": "doc-1", "page": 1, "notebook_id": "nb-abc"},
        }
    ]

    with caplog.at_level(logging.INFO):
        context = builder.build_context(chunks)

    assert "Machine learning architectures." in context

    events = [json.loads(r.message) for r in caplog.records if r.name == "app.rag.context_builder"]
    assert len(events) == 1
    event = events[0]

    assert event["event"] == "context_construction"
    assert event["status"] == "completed"
    assert event["chunks_considered"] == 1
    assert event["chunks_selected"] == 1
    assert event["character_count"] == len(context)
    assert event["estimated_tokens"] > 0
    assert event["token_budget"] == 2500
    assert event["notebook_id"] == "nb-abc"


def test_llm_provider_logs_latency_and_usage(caplog):
    provider = OpenAICompatibleProvider(
        api_key="test-key",
        base_url="https://api.test/v1",
        model="test-model",
    )

    mock_usage = SimpleNamespace(
        prompt_tokens=42,
        completion_tokens=18,
        total_tokens=60,
    )
    provider.client.chat.completions.create = MagicMock(
        return_value=SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="Mocked answer response.")
                )
            ],
            usage=mock_usage,
        )
    )

    with caplog.at_level(logging.INFO):
        res = provider.generate(
            system_prompt="System instructions.",
            user_prompt="User input.",
        )

    assert res == "Mocked answer response."

    events = [json.loads(r.message) for r in caplog.records if r.name == "app.llm.openai_compatible"]
    completed_events = [e for e in events if e["status"] == "completed"]
    assert len(completed_events) == 1

    event = completed_events[0]
    assert event["event"] == "llm_generation"
    assert event["model"] == "test-model"
    assert "duration_ms" in event
    assert event["duration_ms"] is not None
    assert event["input_tokens"] == 42
    assert event["output_tokens"] == 18
    assert event["usage"]["total_tokens"] == 60


def test_llm_provider_logs_usage_unavailable_when_missing(caplog):
    provider = OpenAICompatibleProvider(
        api_key="test-key",
        base_url="https://api.test/v1",
        model="test-model",
    )

    provider.client.chat.completions.create = MagicMock(
        return_value=SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="No usage answer.")
                )
            ]
        )
    )

    with caplog.at_level(logging.INFO):
        provider.generate(
            system_prompt="System instructions.",
            user_prompt="User input.",
        )

    events = [json.loads(r.message) for r in caplog.records if r.name == "app.llm.openai_compatible"]
    completed_events = [e for e in events if e["status"] == "completed"]
    assert len(completed_events) == 1
    assert completed_events[0]["usage"]["status"] == "unavailable"


def test_empty_retrieval_and_empty_context_fallbacks_logged(caplog):
    user_id = uuid4()
    notebook_id = uuid4()

    # 1. Empty retrieval fallback
    retriever_empty = Mock()
    retriever_empty.retrieve.return_value = []
    service = ChatService(retriever=retriever_empty, llm_provider=Mock())

    with caplog.at_level(logging.INFO):
        res1 = service.answer(
            question="Any questions?",
            user_id=user_id,
            notebook_id=notebook_id,
        )

    assert "couldn't find relevant information" in res1["answer"]
    events1 = [json.loads(r.message) for r in caplog.records if r.name == "app.services.chat_service"]
    fallback1_events = [e for e in events1 if e["event"] == "empty_retrieval_fallback"]
    assert len(fallback1_events) == 1
    assert fallback1_events[0]["status"] == "completed"

    chat_completed_1 = [e for e in events1 if e["event"] == "chat_request" and e["status"] == "completed"][0]
    assert chat_completed_1["outcome"] == "empty_retrieval_fallback"

    # 2. Empty context fallback
    caplog.clear()
    retriever_has_chunks = Mock()
    retriever_has_chunks.retrieve.return_value = [{"text": "dummy", "score": 0.5, "metadata": {}}]
    context_builder_empty = Mock()
    context_builder_empty.build_context_with_ledger.return_value = ("    ", EvidenceLedger())
    service2 = ChatService(
        retriever=retriever_has_chunks,
        context_builder=context_builder_empty,
        llm_provider=Mock(),
    )

    with caplog.at_level(logging.INFO):
        res2 = service2.answer(
            question="Any questions?",
            user_id=user_id,
            notebook_id=notebook_id,
        )

    assert "couldn't find usable information" in res2["answer"]
    events2 = [json.loads(r.message) for r in caplog.records if r.name == "app.services.chat_service"]
    fallback2_events = [e for e in events2 if e["event"] == "empty_context_fallback"]
    assert len(fallback2_events) == 1
    assert fallback2_events[0]["status"] == "completed"

    chat_completed_2 = [e for e in events2 if e["event"] == "chat_request" and e["status"] == "completed"][0]
    assert chat_completed_2["outcome"] == "empty_context_fallback"


def test_rag_pipeline_failures_logged_with_appropriate_status(caplog):
    notebook_id = uuid4()
    user_id = uuid4()

    # Embedding failure
    bad_embedding = Mock()
    bad_embedding.embed_query.side_effect = RuntimeError("Embedding service unavailable")
    retriever = Retriever(embedding_service=bad_embedding)

    with caplog.at_level(logging.INFO):
        with pytest.raises(RuntimeError):
            retriever.retrieve(
                query="Question",
                user_id=user_id,
                notebook_id=notebook_id,
            )

    events = [json.loads(r.message) for r in caplog.records if r.name == "app.rag.retriever"]
    failed_embed = [e for e in events if e["event"] == "query_embedding" and e["status"] == "failed"]
    assert len(failed_embed) == 1
    assert failed_embed[0]["error"] == "RuntimeError"

    # Chat request failure
    caplog.clear()
    retriever_ok = Mock()
    retriever_ok.retrieve.return_value = [{"text": "text", "score": 0.9, "metadata": {}}]
    context_ok = Mock()
    context_ok.build_context_with_ledger.return_value = ("Valid context text", EvidenceLedger())
    llm_failing = Mock()
    llm_failing.generate.side_effect = RuntimeError("LLM exploded")

    service = ChatService(
        retriever=retriever_ok,
        context_builder=context_ok,
        llm_provider=llm_failing,
    )

    with caplog.at_level(logging.INFO):
        with pytest.raises(RuntimeError):
            service.answer(
                question="Question",
                user_id=user_id,
                notebook_id=notebook_id,
            )

    chat_events = [json.loads(r.message) for r in caplog.records if r.name == "app.services.chat_service"]
    failed_chat = [e for e in chat_events if e["event"] == "chat_request" and e["status"] == "failed"]
    assert len(failed_chat) == 1
    assert failed_chat[0]["error"] == "RuntimeError"
    assert "duration_ms" in failed_chat[0]


def test_sensitive_content_never_included_in_logs(caplog):
    secret_question = "SECRET_USER_QUESTION_TEXT_XYZ"
    secret_document_text = "SECRET_RETRIEVED_DOCUMENT_CONTENT_123"
    secret_answer = "SECRET_LLM_GENERATED_ANSWER_456"

    retriever_mock = Mock()
    retriever_mock.retrieve.return_value = [
        {
            "text": secret_document_text,
            "score": 0.99,
            "metadata": {"source_id": "safe-source-id", "page": 1},
        }
    ]
    context_builder_mock = Mock()
    context_builder_mock.build_context_with_ledger.return_value = (
        f"[Source: safe.pdf]\n{secret_document_text}",
        EvidenceLedger(),
    )

    llm_mock = Mock()
    llm_mock.generate.return_value = secret_answer

    service = ChatService(
        retriever=retriever_mock,
        context_builder=context_builder_mock,
        llm_provider=llm_mock,
    )

    with caplog.at_level(logging.INFO):
        service.answer(
            question=secret_question,
            user_id=uuid4(),
            notebook_id=uuid4(),
        )

    all_logs = " ".join([r.message for r in caplog.records])

    assert secret_question not in all_logs
    assert secret_document_text not in all_logs
    assert secret_answer not in all_logs


def test_reserved_metadata_fields_cannot_be_overwritten(caplog):
    test_logger = logging.getLogger("test_metadata_integrity")
    token = request_id_var.set("real-req-id-123")

    tampered_meta = {
        "timestamp": "1999-01-01T00:00:00Z",
        "level": "CRITICAL",
        "event": "tampered_event",
        "event_name": "tampered_event_name",
        "request_id": "tampered_req_id",
        "notebook_id": "tampered_nb_id",
        "status": "tampered_status",
        "duration_ms": 999999.0,
        "endpoint": "/spoofed",
        "logger": "spoofed_logger",
        "message": "spoofed_message",
        "error_type": "SpoofedError",
        "status_code": 999,
        "custom_safe_key": "safe_val",
    }

    try:
        with caplog.at_level(logging.INFO):
            log_event(
                test_logger,
                event="real_event",
                status="completed",
                duration_ms=45.6,
                notebook_id="real-nb-id",
                metadata=tampered_meta,
            )
    finally:
        request_id_var.reset(token)

    assert len(caplog.records) == 1
    data = json.loads(caplog.records[0].message)

    assert data["event"] == "real_event"
    assert data["event_name"] == "real_event"
    assert data["level"] == "INFO"
    assert data["request_id"] == "real-req-id-123"
    assert data["notebook_id"] == "real-nb-id"
    assert data["status"] == "completed"
    assert data["duration_ms"] == 45.6
    assert data["timestamp"] != "1999-01-01T00:00:00Z"
    assert "endpoint" not in data
    assert data["logger"] == test_logger.name
    assert "error_type" not in data
    assert "status_code" not in data
    assert data["custom_safe_key"] == "safe_val"
    assert data["metadata"]["event"] == "tampered_event"
    assert data["metadata"]["endpoint"] == "/spoofed"
    assert data["metadata"]["logger"] == "spoofed_logger"

    # Also test JSONFormatter directly with record.metadata
    formatter = JSONFormatter()
    record = logging.LogRecord(
        name="test_formatter",
        level=logging.INFO,
        pathname="test.py",
        lineno=1,
        msg="direct message",
        args=(),
        exc_info=None,
    )
    record.request_id = "real-formatter-req"
    record.metadata = {
        "request_id": "tampered",
        "level": "CRITICAL",
        "status": "fake",
        "endpoint": "/spoofed",
        "message": "spoofed_msg",
    }
    record.status = "valid_status"

    formatted = json.loads(formatter.format(record))
    assert formatted["request_id"] == "real-formatter-req"
    assert formatted["level"] == "INFO"
    assert formatted["status"] == "valid_status"
    assert "endpoint" not in formatted
    assert formatted["message"] == "direct message"


def test_exception_logging_redacts_secrets(caplog):
    secret_token = "SECRET_BEARER_TOKEN_998877"
    fake_exc = ValueError(f"Connection failed with token: {secret_token}")

    formatter = JSONFormatter()
    record = logging.LogRecord(
        name="test_err",
        level=logging.ERROR,
        pathname="test.py",
        lineno=10,
        msg="Safe error message",
        args=(),
        exc_info=(type(fake_exc), fake_exc, None),
    )
    formatted = formatter.format(record)

    # Secret must never appear in formatted JSON
    assert secret_token not in formatted
    data = json.loads(formatted)
    assert data["error_type"] == "ValueError"
    assert "exception" not in data

    # Verify global_exception_handler with an exception containing a secret
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/chat",
        "headers": [],
    }
    request = Request(scope)

    with caplog.at_level(logging.ERROR):
        response = asyncio.run(global_exception_handler(request, fake_exc))

    assert response.status_code == 500
    all_handler_logs = " ".join([r.message for r in caplog.records])
    assert secret_token not in all_handler_logs
    assert secret_token not in response.body.decode()


def test_chat_lifecycle_failure_during_conversation_loading(caplog):
    service = ChatService(retriever=Mock(), context_builder=Mock(), llm_provider=Mock())
    db_mock = Mock()
    notebook_id = uuid4()
    user_id = uuid4()
    bad_conv_id = uuid4()

    with patch("app.services.chat_service.ConversationRepository.get_by_id_and_user", return_value=None):
        with caplog.at_level(logging.INFO):
            with pytest.raises(HTTPException) as exc_info:
                service.answer(
                    question="Test question",
                    user_id=user_id,
                    notebook_id=notebook_id,
                    conversation_id=bad_conv_id,
                    db=db_mock,
                )

    assert exc_info.value.status_code == 404
    events = [json.loads(r.message) for r in caplog.records if r.name == "app.services.chat_service"]
    failed_chats = [e for e in events if e["event"] == "chat_request" and e["status"] == "failed"]
    # Ensure failure is captured and NOT duplicated
    assert len(failed_chats) == 1
    assert failed_chats[0]["error"] == "HTTPException"
    assert "duration_ms" in failed_chats[0]


def test_chat_lifecycle_failure_during_context_building(caplog):
    retriever_mock = Mock()
    retriever_mock.retrieve.return_value = [{"text": "content", "score": 0.9, "metadata": {}}]
    builder_mock = Mock()
    builder_mock.build_context_with_ledger.side_effect = RuntimeError("Context builder failed")

    service = ChatService(
        retriever=retriever_mock,
        context_builder=builder_mock,
        llm_provider=Mock(),
    )

    with caplog.at_level(logging.INFO):
        with pytest.raises(RuntimeError):
            service.answer(
                question="What is this?",
                user_id=uuid4(),
                notebook_id=uuid4(),
            )

    events = [json.loads(r.message) for r in caplog.records if r.name == "app.services.chat_service"]
    failed_chats = [e for e in events if e["event"] == "chat_request" and e["status"] == "failed"]
    assert len(failed_chats) == 1
    assert failed_chats[0]["error"] == "RuntimeError"
    assert "duration_ms" in failed_chats[0]


def test_chat_lifecycle_failure_during_persistence(caplog):
    retriever_mock = Mock()
    retriever_mock.retrieve.return_value = [
        {"text": "content", "score": 0.9, "metadata": {"source_id": "src-1", "page": 1}}
    ]
    builder_mock = Mock()
    builder_mock.build_context_with_ledger.return_value = ("Valid context text", EvidenceLedger())
    llm_mock = Mock()
    llm_mock.generate.return_value = "Valid answer"

    service = ChatService(
        retriever=retriever_mock,
        context_builder=builder_mock,
        llm_provider=llm_mock,
    )

    db_mock = MagicMock()
    db_mock.commit.side_effect = RuntimeError("Database commit error")

    conv_mock = MagicMock()
    conv_mock.id = uuid4()
    conv_mock.notebook_id = uuid4()

    with patch("app.services.chat_service.ConversationRepository.get_by_id_and_user", return_value=conv_mock):
        with caplog.at_level(logging.INFO):
            with pytest.raises(RuntimeError):
                service.answer(
                    question="Test question",
                    user_id=uuid4(),
                    notebook_id=conv_mock.notebook_id,
                    conversation_id=conv_mock.id,
                    db=db_mock,
                )

    db_mock.rollback.assert_called_once()
    events = [json.loads(r.message) for r in caplog.records if r.name == "app.services.chat_service"]

    persistence_failed = [e for e in events if e["event"] == "chat_persistence" and e["status"] == "failed"]
    assert len(persistence_failed) == 1
    assert persistence_failed[0]["error"] == "RuntimeError"

    chat_failed = [e for e in events if e["event"] == "chat_request" and e["status"] == "failed"]
    assert len(chat_failed) == 1
    assert chat_failed[0]["error"] == "RuntimeError"
    assert "duration_ms" in chat_failed[0]


def test_request_endpoint_included_in_request_logs(caplog):
    test_app = FastAPI()
    test_app.add_middleware(CorrelationIdMiddleware)

    test_logger = logging.getLogger("test_endpoint_logger")
    test_filter = RequestIdFilter()
    test_logger.addFilter(test_filter)

    @test_app.get("/api/v1/test-endpoint")
    def sample_endpoint():
        log_event(test_logger, event="endpoint_hit", status="completed")
        test_logger.info("Plain endpoint log")
        return {"status": "ok"}

    client = TestClient(test_app)

    with caplog.at_level(logging.INFO):
        res = client.get("/api/v1/test-endpoint")

    assert res.status_code == 200

    formatter = JSONFormatter()
    records = [r for r in caplog.records if r.name == "test_endpoint_logger"]
    assert len(records) >= 2

    # Check log_event structured JSON
    event_payload = json.loads(records[0].message)
    assert event_payload["endpoint"] == "/api/v1/test-endpoint"

    # Check standard log formatted with JSONFormatter
    plain_formatted = json.loads(formatter.format(records[1]))
    assert plain_formatted["endpoint"] == "/api/v1/test-endpoint"


def test_endpoint_cannot_be_spoofed_by_caller_metadata(caplog):
    test_logger = logging.getLogger("test_spoof_logger")

    # 1. With active endpoint: caller metadata cannot overwrite the real endpoint
    token_ep = endpoint_var.set("/api/v1/legitimate")
    try:
        with caplog.at_level(logging.INFO):
            log_event(
                test_logger,
                event="spoof_attempt_active",
                metadata={"endpoint": "/api/v1/spoofed"},
            )
    finally:
        endpoint_var.reset(token_ep)

    data1 = json.loads(caplog.records[-1].message)
    assert data1["endpoint"] == "/api/v1/legitimate"
    assert data1["metadata"]["endpoint"] == "/api/v1/spoofed"

    # 2. Without active endpoint: caller metadata cannot inject a top-level endpoint
    assert get_endpoint() is None
    with caplog.at_level(logging.INFO):
        log_event(
            test_logger,
            event="spoof_attempt_inactive",
            metadata={"endpoint": "/api/v1/spoofed_without_context"},
        )

    data2 = json.loads(caplog.records[-1].message)
    assert "endpoint" not in data2
    assert data2["metadata"]["endpoint"] == "/api/v1/spoofed_without_context"

    # 3. Formatter direct check with record.metadata
    formatter = JSONFormatter()
    record = logging.LogRecord(
        name="test_formatter_spoof",
        level=logging.INFO,
        pathname="test.py",
        lineno=1,
        msg="direct message",
        args=(),
        exc_info=None,
    )
    record.metadata = {"endpoint": "/api/v1/fake"}
    formatted = json.loads(formatter.format(record))
    assert "endpoint" not in formatted


def test_log_record_attribute_collisions_never_raise_keyerror(caplog):
    test_logger = logging.getLogger("test_collision_logger")

    # Comprehensive set of LogRecord attributes that standard logging would crash on if passed in extra
    collision_keys = {
        "name": "spoofed_name",
        "msg": "spoofed_msg",
        "args": ("x", "y"),
        "levelname": "CRITICAL",
        "levelno": 50,
        "pathname": "/spoofed/path.py",
        "filename": "spoofed.py",
        "module": "spoofed_module",
        "exc_info": None,
        "exc_text": "spoofed_exc_text",
        "stack_info": "spoofed_stack",
        "lineno": 9999,
        "funcName": "spoofed_func",
        "created": 123456789.0,
        "msecs": 456.0,
        "relativeCreated": 789.0,
        "thread": 99999,
        "threadName": "spoofed_thread",
        "process": 88888,
        "processName": "spoofed_process",
        "message": "spoofed_message",
        "asctime": "2026-01-01 00:00:00",
        "logger": "spoofed_logger",
        "metadata": {"nested": "value"},
        "error_type": "SpoofedError",
        "status_code": 999,
        "func": "spoofed_func_var",
        "sinfo": "spoofed_sinfo_var",
        "taskName": "spoofed_task",
    }

    # Must not raise KeyError when passed as metadata dict or kwargs
    collision_kwargs = {k: v for k, v in collision_keys.items() if k not in ("metadata", "logger", "event")}
    with caplog.at_level(logging.INFO):
        # 1. Passed via metadata dict (includes "logger", "metadata", "message", LogRecord attrs)
        log_event(
            test_logger,
            event="safe_event_meta",
            status="completed",
            metadata=collision_keys,
        )
        # 2. Passed via kwargs (includes "msg", "args", "name", "lineno", LogRecord attrs)
        log_event(
            test_logger,
            event="safe_event_kwargs",
            status="completed",
            **collision_kwargs,
        )

    assert len(caplog.records) >= 2
    for record in caplog.records[-2:]:
        data = json.loads(record.message)
        assert data["status"] == "completed"
        assert data["level"] == "INFO"
        assert data["logger"] == "test_collision_logger"
        # Standard LogRecord attributes must not overwrite top-level payload
        assert "args" not in data
        assert "lineno" not in data
        assert "funcName" not in data
        assert "thread" not in data
        assert "process" not in data
        assert "error_type" not in data
        assert "status_code" not in data

    # Metadata dictionary safely retains the caller-supplied values
    data_meta = json.loads(caplog.records[-2].message)
    for k in collision_keys:
        assert k in data_meta["metadata"]


def test_secret_redaction_in_plain_and_structured_logs(caplog):
    secret_logger = logging.getLogger("test_secret_redaction")
    db_secret = "postgresql://rag_user:super_secret_pw@localhost:5432/rag_notebook"
    bearer_secret = "Bearer eyJhbGciOiJIUzI1NiJ9.payload_abc.sig_xyz"
    api_key_secret = "sk-liveSecretKey1234567890"

    with caplog.at_level(logging.INFO):
        secret_logger.info("Connecting %s with %s", db_secret, bearer_secret)
        log_event(
            secret_logger,
            event="auth_check",
            metadata={"api_key": api_key_secret, "note": f"used {bearer_secret}"},
        )

    formatter = JSONFormatter()
    plain_json = formatter.format(caplog.records[-2])
    struct_json = caplog.records[-1].message

    for secret in ("super_secret_pw", "eyJhbGciOiJIUzI1NiJ9", api_key_secret):
        assert secret not in plain_json
        assert secret not in struct_json
    assert "[REDACTED]" in plain_json
    assert "[REDACTED]" in struct_json

