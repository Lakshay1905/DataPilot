"""
DataPilot :: Analysis engine (Phase 3 end state).

This is what makes DataPilot "an AI data analyst" rather than "a chatbot
that generates SQL" (spec section 1's core distinction). It wraps
ai/query_engine.py's single-query pipeline with everything that turns a
raw result into an actual analysis:

    Question
      -> (multi-step decomposition, if needed: ai/planner/multi_step.py)
      -> query engine (ai/query_engine.py — understanding, SQL, execution)
      -> statistical/trend processing (analytics/statistics, analytics/trends)
      -> chart selection (analytics/visualization/chart_selector.py)
      -> data-quality-aware caveats (ai/insights/data_quality_notes.py)
      -> insight generation, grounded in the above (ai/insights/insight_generator.py)

Single entry point: analyze_question().
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import pandas as pd

from config.logging_config import get_logger
from ai.llm_client import LLMClient
from ai.planner.conversation_context import ConversationContext
from ai.planner.query_understanding import understand_query, QueryIntent
from ai.planner.multi_step import plan_sub_questions, MultiStepPlan
from ai.query_engine import answer_question, QueryEngineResponse
from ai.insights.insight_generator import generate_insights, InsightResult
from ai.insights.data_quality_notes import null_column_caveats, incomplete_final_period_caveat
from analytics.statistics.descriptive import (
    rank_and_contribute, describe_column, correlation as compute_correlation,
    RankingResult, CorrelationResult, DescriptiveStats,
)
from analytics.trends.trend_analysis import period_over_period, TrendResult
from analytics.visualization.chart_selector import select_chart, ChartSpec

log = get_logger(__name__)


@dataclass
class AnalysisResponse:
    question: str
    success: bool
    is_multi_step: bool = False

    query_response: QueryEngineResponse | None = None       # single-step case
    sub_responses: list[QueryEngineResponse] = field(default_factory=list)  # multi-step case

    chart_spec: ChartSpec | None = None
    ranking: RankingResult | None = None
    trend: TrendResult | None = None
    stats: DescriptiveStats | None = None
    correlation: CorrelationResult | None = None

    data_quality_notes: list[str] = field(default_factory=list)
    insights: InsightResult | None = None

    error: str | None = None
    duration_ms: float = 0.0

    @property
    def dataframe(self) -> pd.DataFrame:
        if self.query_response is not None:
            return self.query_response.dataframe
        return pd.DataFrame()


def _compute_analytics(df: pd.DataFrame, chart_spec: ChartSpec, intent: QueryIntent) -> dict:
    """Runs the one statistical/trend computation that matches the chosen
    chart shape. Returns a dict of the (at most one) populated result so
    the caller can pass it straight into generate_insights()."""
    out: dict = {"ranking": None, "trend": None, "stats": None, "correlation": None, "extra_facts": []}

    if chart_spec.chart_type in ("bar", "horizontal_bar") and chart_spec.x and chart_spec.y:
        out["ranking"] = rank_and_contribute(df, chart_spec.x, chart_spec.y, top_n=intent.top_n)

    elif chart_spec.chart_type == "line" and chart_spec.x and chart_spec.y:
        out["trend"] = period_over_period(df, chart_spec.x, chart_spec.y)

    elif chart_spec.chart_type == "histogram" and chart_spec.x:
        out["stats"] = describe_column(df, chart_spec.x)

    elif chart_spec.chart_type == "scatter" and chart_spec.x and chart_spec.y:
        out["correlation"] = compute_correlation(df, chart_spec.x, chart_spec.y)

    elif chart_spec.chart_type == "metric":
        out["extra_facts"] = [f"{chart_spec.y}: {chart_spec.metric_value}"]

    elif chart_spec.chart_type == "table":
        preview_rows = df.head(5).to_dict(orient="records")
        out["extra_facts"] = [f"Sample row {i+1}: {row}" for i, row in enumerate(preview_rows)]

    return out


def _analyze_single_step(question: str, llm: LLMClient, intent: QueryIntent,
                          context: ConversationContext | None, max_retries: int | None,
                          start: float) -> AnalysisResponse:
    qr = answer_question(question, llm, context=context, max_retries=max_retries, intent=intent)
    if not qr.success:
        return AnalysisResponse(question=question, success=False, query_response=qr,
                                 error=qr.error, duration_ms=round((time.perf_counter() - start) * 1000, 1))

    chart_spec = select_chart(qr.dataframe, question, wants_ranking=intent.wants_ranking,
                               wants_trend=intent.wants_trend, top_n=intent.top_n)
    computed = _compute_analytics(qr.dataframe, chart_spec, intent)

    dq_notes = list(qr.result_warnings)
    dq_notes += null_column_caveats(qr.final_sql, list(qr.dataframe.columns))
    if computed["trend"] is not None:
        period_labels = [c.period_label for c in computed["trend"].changes]
        note = incomplete_final_period_caveat(period_labels)
        if note:
            dq_notes.append(note)

    insights = generate_insights(
        question, llm,
        ranking=computed["ranking"], trend=computed["trend"],
        stats=computed["stats"], correlation=computed["correlation"],
        data_quality_notes=dq_notes, extra_facts=computed["extra_facts"],
    )

    return AnalysisResponse(
        question=question, success=True, is_multi_step=False, query_response=qr,
        chart_spec=chart_spec, ranking=computed["ranking"], trend=computed["trend"],
        stats=computed["stats"], correlation=computed["correlation"],
        data_quality_notes=dq_notes, insights=insights,
        duration_ms=round((time.perf_counter() - start) * 1000, 1),
    )


def _analyze_multi_step(question: str, llm: LLMClient,
                         context: ConversationContext | None, max_retries: int | None,
                         start: float) -> AnalysisResponse:
    plan: MultiStepPlan = plan_sub_questions(question, llm)
    sub_responses: list[QueryEngineResponse] = []
    extra_facts: list[str] = []

    for sub_q in plan.sub_questions:
        sub_resp = answer_question(sub_q, llm, context=None, max_retries=max_retries)
        sub_responses.append(sub_resp)
        if sub_resp.success and not sub_resp.dataframe.empty:
            preview = sub_resp.dataframe.head(5).to_dict(orient="records")
            extra_facts.append(f'Sub-question "{sub_q}" -> {preview}')
        elif not sub_resp.success:
            extra_facts.append(f'Sub-question "{sub_q}" -> FAILED: {sub_resp.error}')

    any_succeeded = any(r.success for r in sub_responses)
    dq_notes: list[str] = []
    for r in sub_responses:
        if r.success:
            dq_notes += r.result_warnings
            dq_notes += null_column_caveats(r.final_sql, list(r.dataframe.columns))
    # de-dupe while preserving order
    dq_notes = list(dict.fromkeys(dq_notes))

    insights = generate_insights(question, llm, data_quality_notes=dq_notes, extra_facts=extra_facts) \
        if any_succeeded else None

    # Best-effort representative chart: use the last successful sub-response's shape.
    chart_spec = None
    last_success = next((r for r in reversed(sub_responses) if r.success), None)
    if last_success is not None:
        chart_spec = select_chart(last_success.dataframe, question)

    return AnalysisResponse(
        question=question, success=any_succeeded, is_multi_step=True,
        sub_responses=sub_responses, chart_spec=chart_spec,
        data_quality_notes=dq_notes, insights=insights,
        error=None if any_succeeded else "All sub-questions failed.",
        duration_ms=round((time.perf_counter() - start) * 1000, 1),
    )


def analyze_question(question: str, llm: LLMClient,
                      context: ConversationContext | None = None,
                      max_retries: int | None = None) -> AnalysisResponse:
    start = time.perf_counter()
    intent = understand_query(question, llm, context)

    if intent.requires_multi_step:
        return _analyze_multi_step(question, llm, context, max_retries, start)
    return _analyze_single_step(question, llm, intent, context, max_retries, start)