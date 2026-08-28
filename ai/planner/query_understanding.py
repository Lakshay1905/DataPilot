"""
DataPilot :: Query understanding (spec section 2 step 1, section 18).

Turns a raw natural-language question into a structured QueryIntent using
the LLM, informed by the narrowed schema from metadata retrieval and any
prior conversation context. Kept as its own step (rather than folded into
SQL generation) so:
  - the same intent can drive result validation and insight generation later
    without re-deriving it,
  - a bad SQL generation can be retried using the SAME understood intent,
  - intent extraction is independently testable/inspectable (surfaced in
    the Phase 4 "AI / Query Details" transparency panel).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ai.llm_client import LLMClient, LLMError
from ai.planner.conversation_context import ConversationContext
from config.logging_config import get_logger

log = get_logger(__name__)

_SYSTEM_PROMPT = """You are the query-understanding component of DataPilot, an AI data \
analyst for a Northwind-style sales database (orders, products, categories, customers, \
employees, regions, shippers).

Given a user's natural-language analytical question (and optionally recent conversation \
context), extract structured intent. Be conservative: only include what the question \
actually implies, don't invent filters or comparisons that weren't asked for.

Respond with a JSON object with these exact keys:
{
  "categories": [list of one or more of: "revenue","sales","products","customers","regions","trends","employees","shipping","inventory"],
  "metrics": [list of business metrics implied, e.g. "revenue","quantity","order_count","average_order_value"],
  "dimensions": [list of dimensions to group/break down by, e.g. "category","product","customer","region","month"],
  "time_period": string or null describing any time period mentioned (e.g. "last quarter", "1997", "Q1 1997") or null if none mentioned,
  "wants_ranking": true/false — true if asking for "top N" / "best" / "highest" / "lowest",
  "top_n": integer or null — the N in "top N" if a ranking, else null,
  "wants_comparison": true/false — true if comparing two periods/segments,
  "wants_trend": true/false — true if asking how something changed over time,
  "is_follow_up": true/false — true if this question depends on the previous conversation turn to be understood (e.g. uses "that", "it", "compare with previous"),
  "requires_multi_step": true/false — true only if answering requires combining results from more than one distinct analytical query (e.g. "which regions declined AND which categories drove it")
}
"""


@dataclass
class QueryIntent:
    raw_question: str
    categories: list[str] = field(default_factory=list)
    metrics: list[str] = field(default_factory=list)
    dimensions: list[str] = field(default_factory=list)
    time_period: str | None = None
    wants_ranking: bool = False
    top_n: int | None = None
    wants_comparison: bool = False
    wants_trend: bool = False
    is_follow_up: bool = False
    requires_multi_step: bool = False

    @classmethod
    def fallback(cls, question: str) -> "QueryIntent":
        """Used when the LLM call itself fails — lets the pipeline still
        attempt SQL generation with an empty-but-valid intent rather than
        hard-failing the whole request on an intent-extraction hiccup."""
        return cls(raw_question=question)


def understand_query(question: str, llm: LLMClient,
                      context: ConversationContext | None = None) -> QueryIntent:
    user_message = f'User question: "{question}"'
    if context and not context.is_empty:
        user_message += f"\n\n{context.to_prompt_text()}"

    try:
        data = llm.complete_json(_SYSTEM_PROMPT, user_message)
    except LLMError as exc:
        log.warning("Query understanding LLM call failed, using fallback intent: %s", exc)
        return QueryIntent.fallback(question)

    try:
        return QueryIntent(
            raw_question=question,
            categories=list(data.get("categories") or []),
            metrics=list(data.get("metrics") or []),
            dimensions=list(data.get("dimensions") or []),
            time_period=data.get("time_period"),
            wants_ranking=bool(data.get("wants_ranking", False)),
            top_n=data.get("top_n"),
            wants_comparison=bool(data.get("wants_comparison", False)),
            wants_trend=bool(data.get("wants_trend", False)),
            is_follow_up=bool(data.get("is_follow_up", False)),
            requires_multi_step=bool(data.get("requires_multi_step", False)),
        )
    except (TypeError, ValueError) as exc:
        log.warning("Malformed intent JSON from LLM (%s), using fallback intent", exc)
        return QueryIntent.fallback(question)
