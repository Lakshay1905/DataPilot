"""
Test double for ai.llm_client.LLMClient.

Real LLM inference quality can't be unit-tested without a live API key and
non-deterministic model output. What CAN and MUST be tested deterministically
is everything downstream/upstream of the LLM call: prompt construction,
JSON parsing, retry/correction orchestration, validation, and execution.

FakeLLMClient lets tests script exact responses (a queue consumed in order)
so the full pipeline can be exercised against the REAL Postgres database
with predictable, controllable "model output".
"""
from __future__ import annotations

import json

from ai.llm_client import LLMClient, LLMResponse, LLMError


class FakeLLMClient(LLMClient):
    def __init__(self, responses: list[str] | None = None):
        """`responses` is consumed in order, one per call to complete()/
        complete_json(). If exhausted, raises LLMError (simulates the
        conversation running out of scripted turns, which should never
        happen in a well-written test)."""
        self._responses = list(responses or [])
        self.call_log: list[tuple[str, str]] = []  # (system, user_message) pairs

    def queue(self, response: str) -> "FakeLLMClient":
        self._responses.append(response)
        return self

    def queue_json(self, obj: dict) -> "FakeLLMClient":
        self._responses.append(json.dumps(obj))
        return self

    def complete(self, system: str, user_message: str) -> LLMResponse:
        self.call_log.append((system, user_message))
        if not self._responses:
            raise LLMError("FakeLLMClient: no more scripted responses queued.")
        text = self._responses.pop(0)
        return LLMResponse(text=text, model="fake-model", input_tokens=0, output_tokens=0)


class AlwaysFailsLLMClient(LLMClient):
    """Simulates a provider outage / auth failure."""

    def complete(self, system: str, user_message: str) -> LLMResponse:
        raise LLMError("Simulated LLM provider failure.")
