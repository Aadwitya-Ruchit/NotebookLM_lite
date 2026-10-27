
import pytest

from app.llm import factory


@pytest.fixture
def valid_llm_settings(monkeypatch):
    monkeypatch.setattr(factory.settings, "LLM_PROVIDER", "aicredits")
    monkeypatch.setattr(factory.settings, "LLM_API_KEY", "test-key")
    monkeypatch.setattr(
        factory.settings,
        "LLM_BASE_URL",
        "https://api.aicredits.in/v1",
    )
    monkeypatch.setattr(
        factory.settings,
        "LLM_MODEL",
        "openai/gpt-4o-mini",
    )
    monkeypatch.setattr(factory.settings, "LLM_TIMEOUT", 30.0)


def test_factory_creates_configured_provider(
    monkeypatch, valid_llm_settings
):
    expected_provider = object()
    captured = {}

    def fake_provider(**kwargs):
        captured.update(kwargs)
        return expected_provider

    monkeypatch.setattr(
        factory,
        "OpenAICompatibleProvider",
        fake_provider,
    )

    result = factory.get_llm_provider()

    assert result is expected_provider
    assert captured["api_key"] == "test-key"
    assert captured["base_url"] == "https://api.aicredits.in/v1"
    assert captured["model"] == "openai/gpt-4o-mini"
    assert captured["timeout"] == 30.0


def test_factory_rejects_unsupported_provider(
    monkeypatch, valid_llm_settings
):
    monkeypatch.setattr(factory.settings, "LLM_PROVIDER", "unknown")

    with pytest.raises(ValueError, match="Unsupported LLM provider"):
        factory.get_llm_provider()


def test_factory_rejects_missing_api_key(
    monkeypatch, valid_llm_settings
):
    monkeypatch.setattr(factory.settings, "LLM_API_KEY", "")

    with pytest.raises(ValueError, match="LLM_API_KEY"):
        factory.get_llm_provider()


def test_factory_rejects_missing_model(
    monkeypatch, valid_llm_settings
):
    monkeypatch.setattr(factory.settings, "LLM_MODEL", " ")

    with pytest.raises(ValueError, match="LLM_MODEL"):
        factory.get_llm_provider()


def test_factory_rejects_missing_base_url(
    monkeypatch, valid_llm_settings
):
    monkeypatch.setattr(factory.settings, "LLM_BASE_URL", "")

    with pytest.raises(ValueError, match="LLM_BASE_URL"):
        factory.get_llm_provider()
