"""
DataPilot :: LLM client abstraction.

Every AI module (query understanding, SQL generation, SQL correction,
insight generation in Phase 3) talks to an `LLMClient`, never to a
provider SDK directly. This is what makes "swap the model/provider
without rewriting the app" (spec section 18) actually true: add a new
subclass here, flip LLM_PROVIDER in .env, done.

Provider implementations (pick one via LLM_PROVIDER in .env — no code
changes needed to switch):
  - AnthropicLLMClient: real calls via the `anthropic` SDK.
  - GeminiLLMClient: real calls via the `google-genai` SDK.
  - OpenAILLMClient: real calls via the `openai` SDK.
  - NullLLMClient: raised-on-use stand-in returned when no provider/key is
    configured, so the rest of the app can start up and surface a clear,
    actionable error instead of crashing at import time.

Tests inject a further test-double implementation (a fake/scripted client,
see tests/fakes.py) so the orchestration logic downstream of the LLM call
can be verified deterministically without burning real API calls or
depending on model non-determinism.
"""
from __future__ import annotations

import json
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable, TypeVar

from config.settings import LLM
from config.logging_config import get_logger

log = get_logger(__name__)

_T = TypeVar("_T")

# Substrings (checked case-insensitively against the exception message)
# that indicate a TRANSIENT failure worth retrying — provider overload,
# rate limiting, or a network blip — as opposed to something retrying
# won't fix (bad API key, malformed request, etc).
_TRANSIENT_ERROR_HINTS = (
    "503", "unavailable", "overloaded", "high demand",
    "429", "rate limit", "rate_limit", "too many requests",
    "500", "502", "504", "internal server error", "bad gateway",
    "gateway timeout", "service unavailable",
    "timeout", "timed out", "connection reset", "connection aborted",
)


def _is_transient(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(hint in text for hint in _TRANSIENT_ERROR_HINTS)


def _call_with_retries(make_request: Callable[[], _T], *,
                        max_retries: int = 2, base_delay: float = 1.0) -> _T:
    """Retries `make_request()` on transient-looking failures (provider
    overload, rate limits, 5xx, timeouts) with short exponential backoff
    (1s, 2s by default). Non-transient failures (bad auth, malformed
    request) raise immediately on the first attempt — retrying those
    wastes time and just delays a fix the user actually needs to make.

    This is a separate concern from ai/query_engine.py's SQL-correction
    retry loop: that retries with a DIFFERENT prompt after a bad query;
    this retries the SAME request after a flaky provider response.
    """
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            return make_request()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if not _is_transient(exc) or attempt == max_retries:
                raise
            delay = base_delay * (2 ** attempt)
            log.warning("Transient LLM error (attempt %d/%d), retrying in %.1fs: %s",
                        attempt + 1, max_retries + 1, delay, exc)
            time.sleep(delay)
    raise last_exc  # pragma: no cover — unreachable, loop always returns or raises


class LLMError(RuntimeError):
    """Raised when an LLM call fails or is misconfigured."""


@dataclass
class LLMResponse:
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0


class LLMClient(ABC):
    """Minimal interface every provider implementation must satisfy."""

    @abstractmethod
    def complete(self, system: str, user_message: str) -> LLMResponse:
        """Single-turn completion: system prompt + one user message -> text."""
        raise NotImplementedError

    def complete_json(self, system: str, user_message: str) -> dict:
        """Convenience wrapper: ask for JSON, parse it, raise LLMError on
        malformed output rather than silently returning garbage."""
        system_json = system + (
            "\n\nRespond with ONLY a single valid JSON object. "
            "No markdown code fences, no preamble, no explanation."
        )
        response = self.complete(system_json, user_message)
        return _parse_json_response(response.text)


def _parse_json_response(text: str) -> dict:
    cleaned = text.strip()
    # Models frequently wrap JSON in ```json ... ``` even when told not to.
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise LLMError(f"LLM did not return valid JSON: {exc}. Raw text: {cleaned[:500]}") from exc


class AnthropicLLMClient(LLMClient):
    def __init__(self, api_key: str | None = None, model: str | None = None):
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover
            raise LLMError("The 'anthropic' package is not installed. Run: pip install anthropic") from exc

        self._api_key = api_key or LLM.anthropic_api_key
        if not self._api_key:
            raise LLMError(
                "ANTHROPIC_API_KEY is not set. Add it to your .env file. "
                "See .env.example."
            )
        self._model = model or LLM.anthropic_model
        self._client = anthropic.Anthropic(api_key=self._api_key)

    def complete(self, system: str, user_message: str) -> LLMResponse:
        try:
            resp = _call_with_retries(lambda: self._client.messages.create(
                model=self._model,
                max_tokens=LLM.max_tokens,
                system=system,
                messages=[{"role": "user", "content": user_message}],
                # `temperature` isn't a typed kwarg on this SDK version's
                # messages.create signature; extra_body passes it through
                # to the API body directly regardless of SDK version.
                extra_body={"temperature": LLM.temperature},
            ))
        except Exception as exc:  # noqa: BLE001
            log.error("Anthropic API call failed: %s", exc)
            raise LLMError(f"LLM call failed: {exc}") from exc

        text_parts = [block.text for block in resp.content if getattr(block, "type", None) == "text"]
        return LLMResponse(
            text="".join(text_parts),
            model=self._model,
            input_tokens=getattr(resp.usage, "input_tokens", 0),
            output_tokens=getattr(resp.usage, "output_tokens", 0),
        )


class GeminiLLMClient(LLMClient):
    def __init__(self, api_key: str | None = None, model: str | None = None):
        try:
            from google import genai
        except ImportError as exc:  # pragma: no cover
            raise LLMError("The 'google-genai' package is not installed. Run: pip install google-genai") from exc

        self._api_key = api_key or LLM.gemini_api_key
        if not self._api_key:
            raise LLMError(
                "GEMINI_API_KEY is not set. Add it to your .env file. See .env.example."
            )
        self._model = model or LLM.gemini_model
        self._client = genai.Client(api_key=self._api_key)

    def complete(self, system: str, user_message: str) -> LLMResponse:
        from google.genai import types

        try:
            resp = _call_with_retries(lambda: self._client.models.generate_content(
                model=self._model,
                contents=user_message,
                config=types.GenerateContentConfig(
                    system_instruction=system,
                    temperature=LLM.temperature,
                    max_output_tokens=LLM.max_tokens,
                ),
            ))
        except Exception as exc:  # noqa: BLE001
            log.error("Gemini API call failed: %s", exc)
            raise LLMError(f"LLM call failed: {exc}") from exc

        text = resp.text or ""
        usage = getattr(resp, "usage_metadata", None)
        return LLMResponse(
            text=text,
            model=self._model,
            input_tokens=getattr(usage, "prompt_token_count", 0) or 0,
            output_tokens=getattr(usage, "candidates_token_count", 0) or 0,
        )


class OpenAILLMClient(LLMClient):
    def __init__(self, api_key: str | None = None, model: str | None = None):
        try:
            import openai
        except ImportError as exc:  # pragma: no cover
            raise LLMError("The 'openai' package is not installed. Run: pip install openai") from exc

        self._api_key = api_key or LLM.openai_api_key
        if not self._api_key:
            raise LLMError(
                "OPENAI_API_KEY is not set. Add it to your .env file. See .env.example."
            )
        self._model = model or LLM.openai_model
        self._client = openai.OpenAI(api_key=self._api_key)

    def complete(self, system: str, user_message: str) -> LLMResponse:
        try:
            resp = _call_with_retries(lambda: self._client.chat.completions.create(
                model=self._model,
                max_tokens=LLM.max_tokens,
                temperature=LLM.temperature,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user_message},
                ],
            ))
        except Exception as exc:  # noqa: BLE001
            log.error("OpenAI API call failed: %s", exc)
            raise LLMError(f"LLM call failed: {exc}") from exc

        text = resp.choices[0].message.content or ""
        usage = getattr(resp, "usage", None)
        return LLMResponse(
            text=text,
            model=self._model,
            input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            output_tokens=getattr(usage, "completion_tokens", 0) or 0,
        )


class NullLLMClient(LLMClient):
    """Returned when no provider is configured. Fails loudly and clearly
    the moment something actually tries to use it, instead of the app
    crashing at import/startup time."""

    def complete(self, system: str, user_message: str) -> LLMResponse:
        raise LLMError(
            "No LLM provider is configured. Set ANTHROPIC_API_KEY, GEMINI_API_KEY, "
            "or OPENAI_API_KEY (matching LLM_PROVIDER) in your .env file to enable AI features."
        )


# Registry mapping LLM_PROVIDER value -> (client class, the LLMConfig field
# that holds its API key). Adding a new provider is: write the class above,
# add one line here. Nothing else in the codebase needs to change.
_PROVIDER_REGISTRY: dict[str, tuple[type[LLMClient], str]] = {
    "anthropic": (AnthropicLLMClient, "anthropic_api_key"),
    "gemini": (GeminiLLMClient, "gemini_api_key"),
    "openai": (OpenAILLMClient, "openai_api_key"),
}


def get_llm_client() -> LLMClient:
    """Factory: returns the configured provider's client, or a NullLLMClient
    if nothing is configured. This is the ONLY place provider selection
    logic lives — set LLM_PROVIDER in .env to switch providers, no code
    changes needed."""
    provider = LLM.provider.lower().strip()
    entry = _PROVIDER_REGISTRY.get(provider)
    if entry is None:
        log.warning("Unknown LLM_PROVIDER=%r (expected one of %s). Falling back to NullLLMClient.",
                     LLM.provider, list(_PROVIDER_REGISTRY.keys()))
        return NullLLMClient()

    client_cls, key_field = entry
    api_key = getattr(LLM, key_field)
    if not api_key:
        log.warning(
            "LLM_PROVIDER=%s but %s is not set in .env. AI features will raise "
            "LLMError until configured.", provider, key_field.upper(),
        )
        return NullLLMClient()

    return client_cls()
