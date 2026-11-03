import httpx
from openai import APITimeoutError, RateLimitError

from app.core.exceptions import LLMTimeoutError, LLMRateLimitError
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.llm.openai_compatible import OpenAICompatibleProvider


@pytest.fixture
def provider():
    return OpenAICompatibleProvider(
        api_key="test-key",
        base_url="https://api.aicredits.in/v1",
        model="openai/gpt-4o-mini",
    )


def test_generate_returns_response_text(provider):
    provider.client.chat.completions.create = MagicMock(
        return_value=SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="  Hello from the LLM.  ")
                )
            ]
        )
    )

    result = provider.generate(
        system_prompt="You are helpful.",
        user_prompt="Say hello.",
    )

    assert result == "Hello from the LLM."
    provider.client.chat.completions.create.assert_called_once()


def test_generate_rejects_empty_prompts(provider):
    with pytest.raises(ValueError, match="prompts must not be empty"):
        provider.generate(system_prompt=" ", user_prompt="Hello")


def test_generate_rejects_invalid_temperature(provider):
    with pytest.raises(ValueError, match="Temperature"):
        provider.generate(
            system_prompt="Help.",
            user_prompt="Hello.",
            temperature=3,
        )


def test_generate_rejects_invalid_max_tokens(provider):
    with pytest.raises(ValueError, match="max_tokens"):
        provider.generate(
            system_prompt="Help.",
            user_prompt="Hello.",
            max_tokens=0,
        )


def test_generate_rejects_empty_response(provider):
    provider.client.chat.completions.create = MagicMock(
        return_value=SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=" ")
                )
            ]
        )
    )

    with pytest.raises(RuntimeError, match="empty response"):
        provider.generate(
            system_prompt="Help.",
            user_prompt="Hello.",
        )

def test_generate_handles_api_timeout(provider):
    request = httpx.Request(
        "POST",
        "https://api.aicredits.in/v1/chat/completions",
    )

    provider.client.chat.completions.create = MagicMock(
        side_effect=APITimeoutError(request=request)
    )

    with pytest.raises(LLMTimeoutError, match="timed out"):
        provider.generate(
            system_prompt="Help.",
            user_prompt="Hello.",
        )


def test_generate_handles_rate_limit(provider):
    request = httpx.Request(
        "POST",
        "https://api.aicredits.in/v1/chat/completions",
    )

    response = httpx.Response(
        429,
        request=request,
    )

    provider.client.chat.completions.create = MagicMock(
        side_effect=RateLimitError(
            "Rate limit exceeded",
            response=response,
            body=None,
        )
    )

    with pytest.raises(LLMRateLimitError, match="rate limit"):
        provider.generate(
            system_prompt="Help.",
            user_prompt="Hello.",
        )


def test_generate_includes_history_messages(provider):
    provider.client.chat.completions.create = MagicMock(
        return_value=SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="Answer with history.")
                )
            ]
        )
    )

    history = [
        {"role": "user", "content": "Previous question"},
        {"role": "assistant", "content": "Previous answer"},
    ]

    result = provider.generate(
        system_prompt="System instructions.",
        user_prompt="Current question.",
        history=history,
    )

    assert result == "Answer with history."
    messages = provider.client.chat.completions.create.call_args.kwargs["messages"]
    assert len(messages) == 4
    assert messages[0] == {"role": "system", "content": "System instructions."}
    assert messages[1] == {"role": "user", "content": "Previous question"}
    assert messages[2] == {"role": "assistant", "content": "Previous answer"}
    assert messages[3] == {"role": "user", "content": "Current question."}
