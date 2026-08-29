"""
Integration tests for analytics/analysis_engine.py.

Like tests/test_query_engine.py, these run the FULL Phase 3 pipeline
(understanding -> SQL -> execution -> statistics/trends -> chart
selection -> data-quality caveats -> insight generation) against the
REAL Postgres database, with only LLM calls replaced by a scripted
FakeLLMClient.
"""
import json

from analytics.analysis_engine import analyze_question
from tests.fakes import FakeLLMClient

_SINGLE_STEP_INTENT = json.dumps({
    "categories": ["revenue"], "metrics": ["revenue"], "dimensions": ["category"],
    "time_period": None, "wants_ranking": False, "top_n": None,
    "wants_comparison": False, "wants_trend": False, "is_follow_up": False,
    "requires_multi_step": False,
})

_RANKING_INTENT = json.dumps({
    "categories": ["products"], "metrics": ["revenue"], "dimensions": ["product"],
    "time_period": None, "wants_ranking": True, "top_n": 5,
    "wants_comparison": False, "wants_trend": False, "is_follow_up": False,
    "requires_multi_step": False,
})

_TREND_INTENT = json.dumps({
    "categories": ["trends"], "metrics": ["revenue"], "dimensions": ["month"],
    "time_period": None, "wants_ranking": False, "top_n": None,
    "wants_comparison": False, "wants_trend": True, "is_follow_up": False,
    "requires_multi_step": False,
})

_MULTI_STEP_INTENT = json.dumps({
    "categories": ["regions", "products"], "metrics": ["revenue"], "dimensions": [],
    "time_period": None, "wants_ranking": False, "top_n": None,
    "wants_comparison": True, "wants_trend": False, "is_follow_up": False,
    "requires_multi_step": True,
})


def test_ranking_question_produces_ranking_and_chart_and_insights():
    llm = FakeLLMClient([
        _RANKING_INTENT,
        "SELECT product_name, SUM(revenue) AS total_revenue FROM v_order_line_items "
        "GROUP BY product_name ORDER BY total_revenue DESC LIMIT 5",
        "- Product X led with the highest revenue.",  # insight generation call
    ])
    resp = analyze_question("What were the top 5 products by revenue?", llm)
    assert resp.success
    assert resp.is_multi_step is False
    assert resp.chart_spec is not None
    assert resp.chart_spec.chart_type == "horizontal_bar"
    assert resp.ranking is not None
    assert len(resp.ranking.items) == 5
    assert resp.insights is not None
    assert len(resp.insights.bullets) > 0


def test_trend_question_produces_trend_analysis():
    llm = FakeLLMClient([
        _TREND_INTENT,
        "SELECT * FROM v_monthly_revenue ORDER BY order_month_start",
        "- Revenue has been increasing over the period.",
    ])
    resp = analyze_question("Show me the monthly revenue trend", llm)
    assert resp.success
    assert resp.trend is not None
    assert resp.trend.overall_direction in ("increasing", "decreasing", "flat")
    assert resp.chart_spec.chart_type == "line"


def test_revenue_by_category_produces_data_quality_caveat_when_relevant():
    llm = FakeLLMClient([
        _SINGLE_STEP_INTENT,
        "SELECT customer_region, SUM(revenue) AS total_revenue FROM v_order_line_items "
        "GROUP BY customer_region",
        "- Revenue varies significantly by region, though data is incomplete for some.",
    ])
    resp = analyze_question("What is revenue by customer region?", llm)
    assert resp.success
    assert any("region" in note.lower() for note in resp.data_quality_notes)


def test_multi_step_question_decomposes_and_combines():
    llm = FakeLLMClient([
        _MULTI_STEP_INTENT,
        json.dumps({"sub_questions": [
            "What is total revenue by product category?",
            "What is total revenue by customer country?",
        ]}),
        # sub-question 1: its own intent + SQL
        _SINGLE_STEP_INTENT,
        "SELECT category_name, SUM(revenue) AS total_revenue FROM v_order_line_items GROUP BY category_name",
        # sub-question 2: its own intent + SQL
        _SINGLE_STEP_INTENT,
        "SELECT customer_country, SUM(revenue) AS total_revenue FROM v_order_line_items GROUP BY customer_country",
        # final insight synthesis
        "- Categories and countries both show concentrated revenue in a few leaders.",
    ])
    resp = analyze_question("Break down revenue by category and by country", llm)
    assert resp.success
    assert resp.is_multi_step is True
    assert len(resp.sub_responses) == 2
    assert all(r.success for r in resp.sub_responses)
    assert resp.insights is not None
    assert len(resp.insights.bullets) > 0


def test_multi_step_partial_failure_still_returns_success_if_one_succeeds():
    llm = FakeLLMClient([
        _MULTI_STEP_INTENT,
        json.dumps({"sub_questions": ["good question", "bad question"]}),
        _SINGLE_STEP_INTENT,
        "SELECT category_name, SUM(revenue) AS total_revenue FROM v_order_line_items GROUP BY category_name",
        _SINGLE_STEP_INTENT,
        "SELECT * FROM nonexistent_hallucinated_table",  # fails validation
        "SELECT * FROM nonexistent_hallucinated_table",  # retry also fails
        "SELECT * FROM nonexistent_hallucinated_table",  # exhausts retries
        "- Category revenue is concentrated in a few top categories.",
    ])
    resp = analyze_question("multi step with one bad sub-question", llm, max_retries=2)
    assert resp.success  # at least one sub-question succeeded
    assert any(r.success for r in resp.sub_responses)
    assert any(not r.success for r in resp.sub_responses)


def test_kpi_single_value_question_produces_metric_chart():
    llm = FakeLLMClient([
        _SINGLE_STEP_INTENT,
        "SELECT SUM(revenue) AS total_revenue FROM v_order_line_items",
        "- Total revenue across all recorded orders is substantial.",
    ])
    resp = analyze_question("What is our total revenue?", llm)
    assert resp.success
    assert resp.chart_spec.chart_type == "metric"
    assert resp.insights is not None


def test_query_failure_propagates_as_analysis_failure():
    llm = FakeLLMClient([
        _SINGLE_STEP_INTENT,
        "SELECT * FROM totally_made_up_table_one",
        "SELECT * FROM totally_made_up_table_two",
        "SELECT * FROM totally_made_up_table_three",
    ])
    resp = analyze_question("impossible question", llm, max_retries=2)
    assert resp.success is False
    assert resp.error is not None
