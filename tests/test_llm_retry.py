"""Tests for ai/llm_client.py's transient-error retry logic.

Regression coverage for a real issue hit during deployment: a Gemini
503 "high demand" response killed the request immediately with no
retry, which is exactly the kind of brief provider hiccup a short
backoff-and-retry should absorb. time.sleep is monkeypatched to a no-op
so these tests run instantly instead of actually waiting out the
backoff delays.
"""
import pytest

from ai.llm_client import _call_with_retries, _is_transient


@pytest.fixture(autouse=True)
def no_real_sleep(monkeypatch):
    """Never actually sleep in tests — just record that we would have."""
    sleeps = []
    monkeypatch.setattr("ai.llm_client.time.sleep", lambda s: sleeps.append(s))
    return sleeps


def test_is_transient_detects_503_overload():
    assert _is_transient(RuntimeError("503 UNAVAILABLE: high demand"))


def test_is_transient_detects_rate_limit():
    assert _is_transient(RuntimeError("429 Too Many Requests: rate limit exceeded"))


def test_is_transient_detects_timeout():
    assert _is_transient(TimeoutError("Request timed out after 30s"))


def test_is_transient_false_for_auth_error():
    assert not _is_transient(RuntimeError("401 Unauthorized: invalid API key"))


def test_is_transient_false_for_bad_request():
    assert not _is_transient(RuntimeError("400 Bad Request: invalid model name"))


def test_call_with_retries_succeeds_first_try_no_retry_needed(no_real_sleep):
    result = _call_with_retries(lambda: "ok")
    assert result == "ok"
    assert no_real_sleep == []


def test_call_with_retries_retries_transient_then_succeeds(no_real_sleep):
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("503 UNAVAILABLE: high demand")
        return "recovered"

    result = _call_with_retries(flaky, max_retries=2)
    assert result == "recovered"
    assert calls["n"] == 3
    assert len(no_real_sleep) == 2  # slept before attempt 2 and attempt 3


def test_call_with_retries_raises_immediately_for_non_transient(no_real_sleep):
    def always_auth_fails():
        raise RuntimeError("401 Unauthorized: invalid API key")

    with pytest.raises(RuntimeError, match="401 Unauthorized"):
        _call_with_retries(always_auth_fails, max_retries=2)
    assert no_real_sleep == []  # never slept — failed fast on attempt 1


def test_call_with_retries_raises_after_exhausting_retries(no_real_sleep):
    def always_overloaded():
        raise RuntimeError("503 UNAVAILABLE: high demand")

    with pytest.raises(RuntimeError, match="503"):
        _call_with_retries(always_overloaded, max_retries=2)
    assert len(no_real_sleep) == 2  # slept between attempts 1->2 and 2->3, then gave up


def test_call_with_retries_uses_exponential_backoff(no_real_sleep):
    def always_overloaded():
        raise RuntimeError("503 UNAVAILABLE")

    with pytest.raises(RuntimeError):
        _call_with_retries(always_overloaded, max_retries=2, base_delay=1.0)
    assert no_real_sleep == [1.0, 2.0]
