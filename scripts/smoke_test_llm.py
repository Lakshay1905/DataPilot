#!/usr/bin/env python3
"""
DataPilot :: Live LLM smoke test.

Everything in tests/ verifies the pipeline's plumbing (validation,
retry logic, execution, safety) deterministically using a scripted fake
LLM client — that suite passes with zero API costs and no network calls
to an LLM provider.

THIS script is the complement: it makes REAL calls to your configured
LLM provider to confirm actual natural-language-to-SQL and full
analysis quality end to end. Run it once after setting your provider's
API key in .env.

Usage:
    python scripts/smoke_test_llm.py
    python scripts/smoke_test_llm.py "Which employees have the highest sales?"
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.logging_config import get_logger
from ai.llm_client import get_llm_client, LLMError
from ai.planner.conversation_context import ConversationContext
from analytics.analysis_engine import analyze_question

log = get_logger(__name__)

DEFAULT_QUESTIONS = [
    "What were the top 5 products by revenue?",
    "Which category had the highest revenue?",
    "What is the average order value?",
    "Show me the monthly revenue trend",
]


def run_one(question: str, llm, context: ConversationContext) -> bool:
    print(f"\n{'=' * 70}\nQ: {question}\n{'=' * 70}")
    resp = analyze_question(question, llm, context=context)

    if resp.is_multi_step:
        print(f"Multi-step: {len(resp.sub_responses)} sub-question(s)")
        for sr in resp.sub_responses:
            print(f"  - \"{sr.question}\" -> {'OK' if sr.success else 'FAILED: ' + str(sr.error)}")
    else:
        qr = resp.query_response
        print(f"Matched categories : {resp.query_response.matched_categories if qr else []}")
        print(f"Tables considered   : {qr.tables_used if qr else []}")
        if qr:
            print(f"Attempts            : {len(qr.attempts)}")
            for a in qr.attempts:
                status = "OK" if a.succeeded else "FAILED"
                print(f"  attempt {a.attempt_number} [{status}]{' (correction)' if a.is_correction else ''}")
                print(f"    SQL: {a.sql[:200]}")
                if a.validation_errors:
                    print(f"    validation errors: {a.validation_errors}")
                if a.execution_error:
                    print(f"    execution error: {a.execution_error}")

    if not resp.success:
        print(f"\nFAILED: {resp.error}")
        return False

    if not resp.is_multi_step:
        print(f"\nFinal SQL:\n{resp.query_response.final_sql}")
        print(f"\nRows returned: {resp.query_response.row_count} (truncated={resp.query_response.truncated})")
        print(resp.dataframe.head(10).to_string(index=False))
        if resp.chart_spec:
            print(f"\nChart: {resp.chart_spec.chart_type} (x={resp.chart_spec.x}, y={resp.chart_spec.y}) — {resp.chart_spec.reason}")
        if resp.ranking:
            print("\nRanking (label: value, share%):")
            for item in resp.ranking.items:
                print(f"  {item.label}: {item.value} ({item.share_pct}%)")
        if resp.trend:
            print(f"\nTrend: {resp.trend.overall_direction} ({resp.trend.overall_change_pct}% overall change)")

    if resp.insights and resp.insights.bullets:
        print("\nKey Insights:")
        for b in resp.insights.bullets:
            print(f"  - {b}")

    if resp.data_quality_notes:
        print("\nData quality notes:")
        for w in resp.data_quality_notes:
            print(f"  - {w}")
    print(f"\nDuration: {resp.duration_ms}ms")
    return True


def main() -> int:
    try:
        llm = get_llm_client()
        # Force early failure with a clear message if no key is configured,
        # rather than failing confusingly on the first real question.
        from ai.llm_client import NullLLMClient
        if isinstance(llm, NullLLMClient):
            print("No LLM provider configured. Set ANTHROPIC_API_KEY in your .env file.")
            return 1
    except LLMError as exc:
        print(f"LLM client setup failed: {exc}")
        return 1

    questions = sys.argv[1:] or DEFAULT_QUESTIONS
    context = ConversationContext()
    all_ok = True
    for q in questions:
        try:
            ok = run_one(q, llm, context)
            all_ok = all_ok and ok
        except Exception as exc:  # noqa: BLE001
            log.exception("Unexpected error running question %r", q)
            all_ok = False

    print(f"\n{'=' * 70}")
    print("ALL OK" if all_ok else "SOME QUESTIONS FAILED — see above")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())