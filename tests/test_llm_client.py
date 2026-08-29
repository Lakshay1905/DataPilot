"""Tests for ai/llm_client.py."""
import pytest

from ai.llm_client import (
    NullLLMClient, LLMError, _parse_json_response,
    AnthropicLLMClient, GeminiLLMClient, OpenAILLMClient,
    get_llm_client, _PROVIDER_REGISTRY,
)
from tests.fakes import FakeLLMClient


def test_null_llm_client_raises_clear_error():
    client = NullLLMClient()
    with pytest.raises(LLMError, match="No LLM provider is configured"):
        client.complete("system", "user")


def test_parse_json_response_handles_plain_json():
    result = _parse_json_response('{"a": 1, "b": "x"}')
    assert result == {"a": 1, "b": "x"}


def test_parse_json_response_strips_markdown_fences():
    result = _parse_json_response('```json\n{"a": 1}\n```')
    assert result == {"a": 1}


def test_parse_json_response_raises_on_garbage():
    with pytest.raises(LLMError):
        _parse_json_response("not json at all")


def test_fake_llm_client_complete_json_roundtrip():
    client = FakeLLMClient()
    client.queue_json({"categories": ["revenue"], "wants_ranking": True})
    result = client.complete_json("sys", "user")
    assert result == {"categories": ["revenue"], "wants_ranking": True}


def test_fake_llm_client_raises_when_exhausted():
    client = FakeLLMClient()
    with pytest.raises(LLMError):
        client.complete("sys", "user")


def test_fake_llm_client_logs_calls():
    client = FakeLLMClient(["response text"])
    client.complete("my system prompt", "my user message")
    assert client.call_log == [("my system prompt", "my user message")]


# --- Multi-provider support ---

def test_all_three_providers_registered():
    assert set(_PROVIDER_REGISTRY.keys()) == {"anthropic", "gemini", "openai"}


def _fake_llm_config(**overrides):
    """LLMConfig is a frozen dataclass (real settings shouldn't be mutable
    at runtime), so tests build a replacement instance via dataclasses.replace
    and monkeypatch the module-level `LLM` name that get_llm_client() reads,
    rather than trying to mutate the frozen instance in place."""
    import dataclasses
    from config.settings import LLM as real_llm
    return dataclasses.replace(real_llm, **overrides)


def test_anthropic_client_raises_clear_error_without_key(monkeypatch):
    # Explicitly blank out the config-level key rather than relying on
    # .env being empty — a real key in .env (expected once configured)
    # must not make this test pass/fail depending on local setup.
    import ai.llm_client as llm_client_module
    monkeypatch.setattr(llm_client_module, "LLM", _fake_llm_config(anthropic_api_key=""))
    with pytest.raises(LLMError, match="ANTHROPIC_API_KEY is not set"):
        AnthropicLLMClient(api_key="")


def test_gemini_client_raises_clear_error_without_key(monkeypatch):
    import ai.llm_client as llm_client_module
    monkeypatch.setattr(llm_client_module, "LLM", _fake_llm_config(gemini_api_key=""))
    with pytest.raises(LLMError, match="GEMINI_API_KEY is not set"):
        GeminiLLMClient(api_key="")


def test_openai_client_raises_clear_error_without_key(monkeypatch):
    import ai.llm_client as llm_client_module
    monkeypatch.setattr(llm_client_module, "LLM", _fake_llm_config(openai_api_key=""))
    with pytest.raises(LLMError, match="OPENAI_API_KEY is not set"):
        OpenAILLMClient(api_key="")


def test_gemini_client_constructs_with_key():
    # Doesn't make a network call — just verifies the client builds correctly
    # (this is what a bad/missing google-genai install or API mismatch would catch).
    client = GeminiLLMClient(api_key="fake-key-for-construction-test")
    assert client is not None


def test_openai_client_constructs_with_key():
    client = OpenAILLMClient(api_key="fake-key-for-construction-test")
    assert client is not None


def test_get_llm_client_returns_null_client_for_unknown_provider(monkeypatch):
    import ai.llm_client as llm_client_module
    monkeypatch.setattr(llm_client_module, "LLM", _fake_llm_config(provider="not_a_real_provider"))
    client = get_llm_client()
    assert isinstance(client, NullLLMClient)


def test_get_llm_client_returns_null_client_when_key_missing(monkeypatch):
    import ai.llm_client as llm_client_module
    monkeypatch.setattr(llm_client_module, "LLM", _fake_llm_config(provider="gemini", gemini_api_key=""))
    client = get_llm_client()
    assert isinstance(client, NullLLMClient)


def test_get_llm_client_selects_gemini_when_configured(monkeypatch):
    import ai.llm_client as llm_client_module
    monkeypatch.setattr(llm_client_module, "LLM", _fake_llm_config(provider="gemini", gemini_api_key="fake-key"))
    client = get_llm_client()
    assert isinstance(client, GeminiLLMClient)


def test_get_llm_client_selects_openai_when_configured(monkeypatch):
    import ai.llm_client as llm_client_module
    monkeypatch.setattr(llm_client_module, "LLM", _fake_llm_config(provider="openai", openai_api_key="fake-key"))
    client = get_llm_client()
    assert isinstance(client, OpenAILLMClient)


def test_null_client_error_mentions_all_three_env_vars():
    client = NullLLMClient()
    with pytest.raises(LLMError, match="ANTHROPIC_API_KEY.*GEMINI_API_KEY.*OPENAI_API_KEY"):
        client.complete("s", "u")
