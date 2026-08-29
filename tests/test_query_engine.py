"""
Integration tests for ai/query_engine.py.

These run the FULL pipeline (understanding -> retrieval -> generation ->
validation -> execution -> retry -> result validation) against the REAL
Postgres database, with only the LLM calls replaced by a scripted
FakeLLMClient. This proves the orchestration, retry logic, and safety
layers all work correctly together — the one thing it can't prove is the
quality of real model-generated SQL, which requires a live API key
(see scripts/smoke_test_llm.py).
"""
import json

from ai.query_engine import answer_question
from ai.llm_client import LLMError
from ai.planner.conversation_context import ConversationContext
from tests.fakes import FakeLLMClient, AlwaysFailsLLMClient

_INTENT_JSON = json.dumps({
    "categories": ["revenue"], "metrics": ["revenue"], "dimensions": ["category"],
    "time_period": None, "wants_ranking": False, "top_n": None,
    "wants_comparison": False, "wants_trend": False, "is_follow_up": False,
    "requires_multi_step": False,
})


def test_successful_query_first_attempt():
    llm = FakeLLMClient([
        _INTENT_JSON,
        "SELECT category_name, SUM(revenue) AS total_revenue FROM v_order_line_items "
        "GROUP BY category_name ORDER BY total_revenue DESC",
    ])
    resp = answer_question("What is total revenue by category?", llm)
    assert resp.success
    assert len(resp.attempts) == 1
    assert resp.attempts[0].succeeded
    assert resp.row_count == 8  # 8 categories in Northwind
    assert "LIMIT" in resp.final_sql  # auto-added by validator
    assert resp.error is None


def test_retry_recovers_from_hallucinated_table():
    llm = FakeLLMClient([
        _INTENT_JSON,
        "SELECT * FROM sales_fact_table",  # hallucinated, fails validation
        "SELECT * FROM v_order_line_items LIMIT 5",  # corrected
    ])
    resp = answer_question("Show me some sales data", llm)
    assert resp.success
    assert len(resp.attempts) == 2
    assert resp.attempts[0].succeeded is False
    assert "sales_fact_table" in resp.attempts[0].validation_errors[0]
    assert resp.attempts[1].succeeded is True


def test_retry_recovers_from_db_execution_error():
    llm = FakeLLMClient([
        _INTENT_JSON,
        # valid table, but a column that doesn't exist -> DB error, not validation error
        "SELECT nonexistent_column FROM v_order_line_items",
        "SELECT revenue FROM v_order_line_items LIMIT 5",
    ])
    resp = answer_question("some question", llm)
    assert resp.success
    assert len(resp.attempts) == 2
    assert resp.attempts[0].execution_error is not None
    assert resp.attempts[1].succeeded


def test_exhausts_retries_and_reports_failure():
    llm = FakeLLMClient([
        _INTENT_JSON,
        "SELECT * FROM table_one",
        "SELECT * FROM table_two",
        "SELECT * FROM table_three",
    ])
    resp = answer_question("impossible question", llm, max_retries=2)
    assert resp.success is False
    assert len(resp.attempts) == 3  # 1 initial + 2 retries
    assert resp.error is not None
    assert "3 attempt" in resp.error


def test_llm_failure_during_generation_handled_gracefully():
    llm = AlwaysFailsLLMClient()
    resp = answer_question("any question", llm)
    assert resp.success is False
    # The error message should be the LLMError's own text, not re-wrapped
    # with a duplicate "LLM call failed:" prefix (a real bug this
    # regression-tests: query_engine.py used to add its own "LLM call
    # failed:" on top of the provider client's own "LLM call failed:
    # ...", producing a confusing doubled message).
    assert "LLM call failed: LLM call failed" not in (resp.error or "")


def test_llm_failure_error_message_not_double_prefixed():
    """Real provider clients (ai/llm_client.py's Anthropic/Gemini/OpenAI
    implementations) raise LLMError with their own "LLM call failed: ..."
    prefix already applied. This reproduces that exact shape via a fake
    client and confirms query_engine.py doesn't add a second prefix on
    top of it — the bug hit during deployment (a real Gemini 503 came
    through as "LLM call failed: LLM call failed: 503 UNAVAILABLE...")."""
    class RealisticFailureLLMClient(FakeLLMClient):
        def complete(self, system: str, user_message: str):
            raise LLMError("LLM call failed: 503 UNAVAILABLE: high demand")

    resp = answer_question("any question", RealisticFailureLLMClient())
    assert resp.success is False
    assert resp.error == "LLM call failed: 503 UNAVAILABLE: high demand"
    assert resp.error.count("LLM call failed:") == 1
    assert "LLM call failed" in resp.error


def test_conversation_context_updated_on_success():
    ctx = ConversationContext()
    llm = FakeLLMClient([
        _INTENT_JSON,
        "SELECT category_name, SUM(revenue) AS total_revenue FROM v_order_line_items GROUP BY category_name",
    ])
    answer_question("total revenue by category", llm, context=ctx)
    assert len(ctx.turns) == 1
    assert ctx.turns[0].success is True
    assert ctx.turns[0].question == "total revenue by category"


def test_conversation_context_updated_on_failure_too():
    ctx = ConversationContext()
    llm = FakeLLMClient([_INTENT_JSON, "SELECT * FROM nope"], )
    answer_question("bad question", llm, context=ctx, max_retries=0)
    assert len(ctx.turns) == 1
    assert ctx.turns[0].success is False


def test_result_warnings_populated_for_query_result():
    llm = FakeLLMClient([
        _INTENT_JSON,
        "SELECT customer_region, SUM(revenue) AS total_revenue FROM v_order_line_items GROUP BY customer_region",
    ])
    resp = answer_question("revenue by customer region", llm)
    assert resp.success
    # customer_region is known to be mostly NULL in this dataset (non-US customers)
    assert any("NULL" in w for w in resp.result_warnings)


def test_response_includes_intent_and_matched_categories():
    llm = FakeLLMClient([
        _INTENT_JSON,
        "SELECT SUM(revenue) AS total_revenue FROM v_order_line_items",
    ])
    resp = answer_question("total revenue", llm)
    assert resp.intent is not None
    assert resp.intent.categories == ["revenue"]
    assert "revenue" in resp.matched_categories
