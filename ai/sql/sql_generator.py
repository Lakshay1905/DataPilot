"""
DataPilot :: SQL generation (spec section 7) and correction (spec section 8's
retry loop).

Two entry points:
  - generate_sql(): first-pass generation from question + narrowed schema
    + intent + conversation context.
  - correct_sql(): given a failed attempt and the DB's error message,
    produce a fixed query. Used by ai/query_engine.py's bounded retry loop.

Both return raw text extracted from the LLM response — NOT validated or
safe to execute yet. Callers MUST run the result through
ai.validation.sql_validator.validate_sql() before execution.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ai.llm_client import LLMClient, LLMError
from ai.planner.conversation_context import ConversationContext
from ai.planner.query_understanding import QueryIntent
from ai.schema.metadata_retrieval import RetrievedSchema

_SYSTEM_PROMPT = """You are the SQL-generation component of DataPilot, an AI data \
analyst. You write PostgreSQL queries against a Northwind-style sales database.

Rules:
- Output ONLY the SQL query. No markdown code fences, no explanation, no comments.
- Use ONLY the tables/views and columns given in the schema below — never invent a \
table or column name.
- Prefer the pre-joined/pre-aggregated views (v_order_line_items, v_order_summary, \
v_monthly_revenue) over manually joining the base tables, unless the question needs a \
base table not covered by those views (e.g. supplier or employee-territory details).
- The data only covers the date range given below. If the question references a \
relative time period ("last quarter", "this year"), interpret it relative to the MAX \
date in that range, not today's real-world date — this is historical data, not live data.
- Always write a single SELECT statement (CTEs with WITH are fine). Never write \
INSERT/UPDATE/DELETE/DROP/ALTER or any other data-modifying statement.
- For "top N" questions, use ORDER BY ... DESC/ASC LIMIT N.
- Round monetary aggregates to 2 decimal places with ROUND(x::numeric, 2).
- Alias aggregate columns with clear, descriptive names (e.g. total_revenue, not sum_1).
"""

_CORRECTION_SYSTEM_PROMPT = """You are the SQL-correction component of DataPilot. \
A previously generated PostgreSQL query failed to execute. Given the original question, \
the schema, the failed SQL, and the database error message, produce a corrected query \
that fixes the problem.

Rules: same as SQL generation — output ONLY the corrected SQL, no markdown, no \
explanation, use only the given schema, single SELECT/CTE statement only.
"""


@dataclass
class GeneratedSQL:
    sql: str
    attempt: int = 1
    is_correction: bool = False


def _extract_sql(text: str) -> str:
    """Strip markdown code fences if the model included them despite
    instructions not to — models do this often enough to handle it."""
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:sql)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _build_user_message(question: str, schema: RetrievedSchema,
                         intent: QueryIntent | None,
                         context: ConversationContext | None) -> str:
    parts = [schema.to_prompt_text(), "", f'Question: "{question}"']
    if intent:
        hints = []
        if intent.time_period:
            hints.append(f"time period mentioned: {intent.time_period}")
        if intent.wants_ranking:
            hints.append(f"this is a ranking/top-N question (N={intent.top_n or 'unspecified, use 10'})")
        if intent.wants_trend:
            hints.append("this asks about change/trend over time")
        if intent.wants_comparison:
            hints.append("this asks for a comparison between two periods or segments")
        if intent.dimensions:
            hints.append(f"likely grouping dimension(s): {', '.join(intent.dimensions)}")
        if hints:
            parts.append("Hints: " + "; ".join(hints))
    if context and not context.is_empty:
        parts.append("")
        parts.append(context.to_prompt_text())
    return "\n".join(parts)


def generate_sql(question: str, schema: RetrievedSchema, llm: LLMClient,
                  intent: QueryIntent | None = None,
                  context: ConversationContext | None = None) -> GeneratedSQL:
    user_message = _build_user_message(question, schema, intent, context)
    try:
        response = llm.complete(_SYSTEM_PROMPT, user_message)
    except LLMError:
        raise
    return GeneratedSQL(sql=_extract_sql(response.text), attempt=1, is_correction=False)


def correct_sql(question: str, schema: RetrievedSchema, failed_sql: str,
                 error_message: str, llm: LLMClient, attempt: int) -> GeneratedSQL:
    user_message = (
        f"{schema.to_prompt_text()}\n\n"
        f'Original question: "{question}"\n\n'
        f"Failed SQL:\n{failed_sql}\n\n"
        f"Database error:\n{error_message}\n\n"
        "Produce the corrected SQL."
    )
    response = llm.complete(_CORRECTION_SYSTEM_PROMPT, user_message)
    return GeneratedSQL(sql=_extract_sql(response.text), attempt=attempt, is_correction=True)
