"""Adapter for LLM APIs that support the OpenAI chat-completions format."""

from openai import OpenAI, APITimeoutError, RateLimitError

from app.core.exceptions import LLMTimeoutError, LLMRateLimitError
from app.llm.base import BaseLLMProvider


class OpenAICompatibleProvider(BaseLLMProvider):
    """Call an OpenAI-compatible API such as AICredits."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        timeout: float = 30.0,
    ) -> None:
        if not api_key.strip():
            raise ValueError("LLM API key must not be empty.")

        if not base_url.strip():
            raise ValueError("LLM base URL must not be empty.")

        if not model.strip():
            raise ValueError("LLM model must not be empty.")

        self.model = model
        self.client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=2,
        )

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_tokens: int = 1000,
        history: list[dict[str, str]] | None = None,
    ) -> str:
        if not system_prompt.strip() or not user_prompt.strip():
            raise ValueError("System and user prompts must not be empty.")

        if not 0 <= temperature <= 2:
            raise ValueError("Temperature must be between 0 and 2.")

        if max_tokens <= 0:
            raise ValueError("max_tokens must be greater than zero.")

        messages = [{"role": "system", "content": system_prompt}]
        if history:
            for item in history:
                messages.append({
                    "role": str(item["role"]),
                    "content": str(item["content"]),
                })
        messages.append({"role": "user", "content": user_prompt})

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )

        except APITimeoutError as exc:
            raise LLMTimeoutError(
                "The LLM provider request timed out."
            ) from exc

        except RateLimitError as exc:
            raise LLMRateLimitError(
                "The LLM provider rate limit was exceeded."
            ) from exc

        content = response.choices[0].message.content

        if not content or not content.strip():
            raise RuntimeError(
                "The LLM provider returned an empty response."
            )

        return content.strip()
