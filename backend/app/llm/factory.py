
"""Create an LLM provider from application configuration."""

from app.core.config import settings
from app.llm.base import BaseLLMProvider
from app.llm.openai_compatible import OpenAICompatibleProvider


def get_llm_provider() -> BaseLLMProvider:
    """Build the configured LLM provider."""

    provider = settings.LLM_PROVIDER.strip().lower()

    supported_providers = {"aicredits", "openai", "gemini"}

    if provider not in supported_providers:
        raise ValueError(
            f"Unsupported LLM provider: {provider}. "
            f"Supported providers: {', '.join(sorted(supported_providers))}"
        )

    if not settings.LLM_API_KEY.strip():
        raise ValueError("LLM_API_KEY is not configured.")

    if not settings.LLM_MODEL.strip():
        raise ValueError("LLM_MODEL is not configured.")

    base_url = settings.LLM_BASE_URL.strip()

    if not base_url:
        raise ValueError("LLM_BASE_URL is not configured.")

    # All three can use this adapter when their configured endpoint
    # supports the OpenAI chat-completions API format.
    return OpenAICompatibleProvider(
        api_key=settings.LLM_API_KEY,
        base_url=base_url,
        model=settings.LLM_MODEL,
        timeout=settings.LLM_TIMEOUT,
        provider_name=provider,
    )
