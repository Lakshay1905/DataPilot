"""Tests for ai/insights/insight_generator.py.

The most important property to test here isn't "does it call the LLM" —
it's "is the fact list built correctly from the pure-Python analytics
results", since that fact list is the only thing standing between the
LLM and inventing numbers. Several tests below inspect the exact prompt
sent to the (fake) LLM to verify every fact came from the real computed
result, not from the question text or the model's imagination.
"""
from analytics.statistics.descriptive import rank_and_contribute, RankingResult, RankedItem
from analytics.trends.trend_analysis import period_over_period
from ai.insights.insight_generator import generate_insights, _build_facts
from tests.fakes import FakeLLMClient, AlwaysFailsLLMClient
import pandas as pd


def test_build_facts_from_ranking_includes_exact_computed_numbers():
    ranking = RankingResult(metric_column="revenue", label_column="product", total=1000.0,
                             items=[RankedItem(label="Widget A", value=400.0, share_pct=40.0)])
    facts = _build_facts("q", ranking=ranking)
    assert any("Widget A" in f and "400.0" in f and "40.0" in f for f in facts)
    assert any("1000.0" in f for f in facts)


def test_build_facts_from_trend_includes_direction_and_change():
    df = pd.DataFrame({"month": range(4), "revenue": [100, 110, 121, 133]})
    trend = period_over_period(df, "month", "revenue")
    facts = _build_facts("q", trend=trend)
    assert any("increasing" in f for f in facts)
    assert any(str(trend.overall_change_pct) in f for f in facts)


def test_build_facts_includes_data_quality_caveats_verbatim():
    facts = _build_facts("q", data_quality_notes=["ship_region missing for 61% of rows"])
    assert any("DATA QUALITY CAVEAT" in f and "61%" in f for f in facts)


def test_generate_insights_returns_empty_when_no_facts():
    llm = FakeLLMClient()  # no responses queued — should never be called
    result = generate_insights("some question", llm)
    assert result.bullets == []
    assert result.facts_used == []


def test_generate_insights_sends_only_computed_facts_to_llm():
    llm = FakeLLMClient(["- Widget A drove 40% of revenue."])
    ranking = RankingResult(metric_column="revenue", label_column="product", total=1000.0,
                             items=[RankedItem(label="Widget A", value=400.0, share_pct=40.0)])
    generate_insights("top product?", llm, ranking=ranking)
    system, user_message = llm.call_log[0]
    assert "Widget A" in user_message
    assert "400.0" in user_message
    assert "FACTS" in user_message
    assert "never invent" in system.lower() or "must not" in system.lower() or "only" in system.lower()


def test_generate_insights_parses_bullets():
    llm = FakeLLMClient(["- First insight.\n- Second insight.\n- Third insight."])
    ranking = RankingResult(metric_column="revenue", label_column="product", total=100.0,
                             items=[RankedItem(label="A", value=100.0, share_pct=100.0)])
    result = generate_insights("q", llm, ranking=ranking)
    assert result.bullets == ["First insight.", "Second insight.", "Third insight."]


def test_generate_insights_falls_back_to_raw_facts_on_llm_failure():
    llm = AlwaysFailsLLMClient()
    ranking = RankingResult(metric_column="revenue", label_column="product", total=100.0,
                             items=[RankedItem(label="A", value=100.0, share_pct=100.0)])
    result = generate_insights("q", llm, ranking=ranking)
    assert len(result.bullets) > 0  # degraded but not empty — facts surfaced directly
    assert any("A" in b for b in result.bullets)


def test_generate_insights_includes_extra_facts():
    llm = FakeLLMClient(["- Total revenue is 5000."])
    generate_insights("total revenue?", llm, extra_facts=["total_revenue: 5000"])
    _, user_message = llm.call_log[0]
    assert "5000" in user_message
