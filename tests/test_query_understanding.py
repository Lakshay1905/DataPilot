"""Tests for ai/planner/query_understanding.py."""
from ai.planner.query_understanding import understand_query, QueryIntent
from tests.fakes import FakeLLMClient, AlwaysFailsLLMClient


def test_understand_query_parses_full_intent():
    llm = FakeLLMClient()
    llm.queue_json({
        "categories": ["revenue", "products"],
        "metrics": ["revenue"],
        "dimensions": ["product"],
        "time_period": "last quarter",
        "wants_ranking": True,
        "top_n": 5,
        "wants_comparison": False,
        "wants_trend": False,
        "is_follow_up": False,
        "requires_multi_step": False,
    })
    intent = understand_query("What were our top 5 products by revenue last quarter?", llm)
    assert intent.categories == ["revenue", "products"]
    assert intent.wants_ranking is True
    assert intent.top_n == 5
    assert intent.time_period == "last quarter"


def test_understand_query_handles_missing_optional_keys():
    llm = FakeLLMClient()
    llm.queue_json({"categories": ["revenue"]})  # sparse response
    intent = understand_query("total revenue?", llm)
    assert intent.categories == ["revenue"]
    assert intent.metrics == []
    assert intent.wants_ranking is False
    assert intent.top_n is None


def test_understand_query_falls_back_gracefully_on_llm_failure():
    llm = AlwaysFailsLLMClient()
    intent = understand_query("some question", llm)
    assert isinstance(intent, QueryIntent)
    assert intent.raw_question == "some question"
    assert intent.categories == []


def test_understand_query_falls_back_on_malformed_json_shape():
    llm = FakeLLMClient()
    llm.queue('{"categories": "not_a_list_should_still_work_as_string_iter"}')
    # a string is iterable in Python but list(str) would char-split; make sure
    # we handle this reasonably rather than crashing
    intent = understand_query("question", llm)
    assert isinstance(intent, QueryIntent)


def test_understand_query_includes_conversation_context_in_prompt():
    from ai.planner.conversation_context import ConversationContext, ConversationTurn
    ctx = ConversationContext()
    ctx.add_turn(ConversationTurn(question="prev q", sql="SELECT 1", tables_used=["orders"],
                                   result_summary="ok", row_count=1, success=True))
    llm = FakeLLMClient()
    llm.queue_json({"categories": ["revenue"], "is_follow_up": True})
    understand_query("compare that with last month", llm, ctx)
    _, user_message = llm.call_log[0]
    assert "prev q" in user_message
