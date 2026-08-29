"""
DataPilot :: Insight generation (spec section 13).

CRITICAL DESIGN CONSTRAINT: the LLM never computes a number here. Every
number that can appear in an insight is computed FIRST by pure pandas/
numpy code (analytics/statistics, analytics/trends) and handed to the
LLM as a list of "facts" it may narrate but not alter. The system prompt
enforces this explicitly, and the fact list is built with an easy-to-audit
`_build_facts()` step so what the model is allowed to say is inspectable
independent of what it actually says (surfaced in the Phase 4
transparency panel).

This keeps "the LLM must never invent metrics" true by construction
rather than by hoping the model behaves.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from ai.llm_client import LLMClient, LLMError
from analytics.statistics.descriptive import RankingResult, CorrelationResult, DescriptiveStats
from analytics.trends.trend_analysis import TrendResult
from config.logging_config import get_logger

log = get_logger(__name__)

_SYSTEM_PROMPT = """You are the insight-generation component of DataPilot, an AI data \
analyst. You are given a list of FACTS that were already computed by deterministic code \
from real query results — you did not compute them and must not alter them.

Rules (strict):
- Use ONLY the numbers given in the FACTS list. Never compute, estimate, round differently, \
or invent any number not present in FACTS.
- Do not introduce any metric, entity, date, or comparison that isn't in FACTS or the question.
- Write 2-5 short, concise bullet points a business analyst would find useful, in plain \
English, business-appropriate tone. No preamble, no "Key Insights:" header — just the bullets.
- If FACTS contains a data-quality caveat, include it as a bullet or brief note — don't ignore it.
- If FACTS is sparse (e.g. only a single total), it's fine to write just 1-2 bullets. \
Do not pad with generic filler.
- Do NOT use markdown headers. Use plain "- " bullet points only.
"""


@dataclass
class InsightFact:
    text: str


@dataclass
class InsightResult:
    bullets: list[str] = field(default_factory=list)
    facts_used: list[str] = field(default_factory=list)
    raw_text: str = ""


def _build_facts(question: str,
                  ranking: RankingResult | None = None,
                  trend: TrendResult | None = None,
                  stats: DescriptiveStats | None = None,
                  correlation: CorrelationResult | None = None,
                  data_quality_notes: list[str] | None = None,
                  extra_facts: list[str] | None = None) -> list[str]:
    facts: list[str] = []

    if ranking:
        facts.append(f"Total {ranking.metric_column} across all rows: {ranking.total}")
        for item in ranking.items:
            facts.append(f"{item.label}: {ranking.metric_column}={item.value} ({item.share_pct}% of total)")

    if trend:
        facts.append(f"Overall trend direction for {trend.metric_column}: {trend.overall_direction}")
        if trend.overall_change_pct is not None:
            facts.append(f"Change from first to last period: {trend.overall_change_pct}%")
        if trend.r_squared is not None:
            facts.append(f"Trend fit quality (R-squared, 0-1): {trend.r_squared}")
        for change in trend.changes[-3:]:  # most recent periods are usually most relevant
            if change.change_pct is not None:
                facts.append(f"{change.period_label}: {trend.metric_column}={change.value} "
                              f"({'+' if change.change_pct >= 0 else ''}{change.change_pct}% vs prior period)")

    if stats:
        facts.append(
            f"{stats.column}: count={stats.count}, mean={stats.mean}, median={stats.median}, "
            f"std={stats.std}, min={stats.min}, max={stats.max}, p25={stats.p25}, p75={stats.p75}"
        )

    if correlation:
        facts.append(
            f"Correlation between {correlation.column_x} and {correlation.column_y}: "
            f"r={correlation.pearson_r} ({correlation.strength}, n={correlation.n})"
        )

    if data_quality_notes:
        facts.extend(f"DATA QUALITY CAVEAT: {note}" for note in data_quality_notes)

    if extra_facts:
        facts.extend(extra_facts)

    return facts


def generate_insights(question: str, llm: LLMClient,
                       ranking: RankingResult | None = None,
                       trend: TrendResult | None = None,
                       stats: DescriptiveStats | None = None,
                       correlation: CorrelationResult | None = None,
                       data_quality_notes: list[str] | None = None,
                       extra_facts: list[str] | None = None) -> InsightResult:
    facts = _build_facts(question, ranking, trend, stats, correlation, data_quality_notes, extra_facts)

    if not facts:
        return InsightResult(bullets=[], facts_used=[], raw_text="")

    facts_block = "\n".join(f"- {f}" for f in facts)
    user_message = f'Question: "{question}"\n\nFACTS (computed, not from you):\n{facts_block}'

    try:
        response = llm.complete(_SYSTEM_PROMPT, user_message)
    except LLMError as exc:
        log.warning("Insight generation LLM call failed: %s", exc)
        # Deterministic fallback: surface the raw facts rather than nothing.
        return InsightResult(bullets=[f.replace("DATA QUALITY CAVEAT: ", "Note: ") for f in facts],
                              facts_used=facts, raw_text="")

    bullets = [
        line.lstrip("-•* ").strip()
        for line in response.text.strip().splitlines()
        if line.strip()
    ]
    return InsightResult(bullets=bullets, facts_used=facts, raw_text=response.text)
