"""Provider-independent interface for LLM answer generation."""

from abc import ABC, abstractmethod


class BaseLLMProvider(ABC):
    """Contract that all LLM providers must implement."""

    @abstractmethod
    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_tokens: int = 1000,
        history: list[dict[str, str]] | None = None,
    ) -> str:
        """Generate a text response from system and user prompts."""
        raise NotImplementedError
