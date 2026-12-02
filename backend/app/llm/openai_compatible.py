"""Adapter for LLM APIs that support the OpenAI chat-completions format."""

import logging
import time
from typing import Any
from openai import OpenAI, APITimeoutError, RateLimitError

from app.core.exceptions import LLMTimeoutError, LLMRateLimitError
from app.core.logger import log_event
from app.core.metrics import metrics_collector
from app.llm.base import BaseLLMProvider

logger = logging.getLogger(__name__)


class OpenAICompatibleProvider(BaseLLMProvider):
    """Call an OpenAI-compatible API such as AICredits."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        timeout: float = 30.0,
        provider_name: str = "openai_compatible",
    ) -> None:
        if not api_key.strip():
            raise ValueError("LLM API key must not be empty.")

        if not base_url.strip():
            raise ValueError("LLM base URL must not be empty.")

        if not model.strip():
            raise ValueError("LLM model must not be empty.")

        self.model = model
        self.provider_name = provider_name
        self.last_usage: dict[str, Any] | None = None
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

        log_event(
            logger,
            event="llm_generation",
            status="started",
            provider=self.provider_name,
            model=self.model,
            max_tokens=max_tokens,
            temperature=temperature,
        )

        t0 = time.perf_counter()
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )

        except APITimeoutError as exc:
            duration_ms = round((time.perf_counter() - t0) * 1000, 2)
            metrics_collector.record_llm_generation(
                duration_ms, success=False, error_type="LLMTimeoutError"
            )
            log_event(
                logger,
                event="llm_generation",
                level=logging.ERROR,
                status="failed",
                duration_ms=duration_ms,
                provider=self.provider_name,
                model=self.model,
                error="LLMTimeoutError",
            )
            raise LLMTimeoutError(
                "The LLM provider request timed out."
            ) from exc

        except RateLimitError as exc:
            duration_ms = round((time.perf_counter() - t0) * 1000, 2)
            metrics_collector.record_llm_generation(
                duration_ms, success=False, error_type="LLMRateLimitError"
            )
            log_event(
                logger,
                event="llm_generation",
                level=logging.ERROR,
                status="failed",
                duration_ms=duration_ms,
                provider=self.provider_name,
                model=self.model,
                error="LLMRateLimitError",
            )
            raise LLMRateLimitError(
                "The LLM provider rate limit was exceeded."
            ) from exc

        except Exception as exc:
            duration_ms = round((time.perf_counter() - t0) * 1000, 2)
            err_name = type(exc).__name__
            metrics_collector.record_llm_generation(
                duration_ms, success=False, error_type=err_name
            )
            log_event(
                logger,
                event="llm_generation",
                level=logging.ERROR,
                status="failed",
                duration_ms=duration_ms,
                provider=self.provider_name,
                model=self.model,
                error=err_name,
            )
            raise

        duration_ms = round((time.perf_counter() - t0) * 1000, 2)

        # Inspect token usage safely
        raw_usage = getattr(response, "usage", None)
        if raw_usage is not None:
            usage_data: dict[str, Any] = {
                "prompt_tokens": getattr(raw_usage, "prompt_tokens", None),
                "completion_tokens": getattr(raw_usage, "completion_tokens", None),
                "total_tokens": getattr(raw_usage, "total_tokens", None),
            }
        else:
            usage_data = {"status": "unavailable"}

        self.last_usage = usage_data

        content = response.choices[0].message.content

        if not content or not content.strip():
            metrics_collector.record_llm_generation(
                duration_ms, success=False, usage=usage_data, error_type="EmptyResponse"
            )
            log_event(
                logger,
                event="llm_generation",
                level=logging.ERROR,
                status="failed",
                duration_ms=duration_ms,
                provider=self.provider_name,
                model=self.model,
                error="EmptyResponse",
                usage=usage_data,
            )
            raise RuntimeError(
                "The LLM provider returned an empty response."
            )

        metrics_collector.record_llm_generation(
            duration_ms, success=True, usage=usage_data
        )
        log_event(
            logger,
            event="llm_generation",
            status="completed",
            duration_ms=duration_ms,
            provider=self.provider_name,
            model=self.model,
            usage=usage_data,
            input_tokens=usage_data.get("prompt_tokens") if isinstance(usage_data, dict) else None,
            output_tokens=usage_data.get("completion_tokens") if isinstance(usage_data, dict) else None,
        )

        return content.strip()
