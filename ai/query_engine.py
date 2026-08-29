"""
DataPilot :: Query engine orchestrator (Phase 2 end state).

Wires together every Phase 2 component into the pipeline from spec
section 8's diagram:

    Question
      -> query understanding (ai/planner/query_understanding.py)
      -> schema retrieval (ai/schema/metadata_retrieval.py)
      -> SQL generation (ai/sql/sql_generator.py)
      -> SQL validation (ai/validation/sql_validator.py)
      -> execution (database/queries/executor.py, read-only role)
      -> [on failure: error analysis -> SQL correction -> retry, bounded]
      -> result validation (ai/validation/result_validator.py)

Each step is independently testable and swappable; this module only
sequences them and applies the bounded-retry policy. Nothing here talks
to Postgres or an LLM provider directly — it only calls the abstractions.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import pandas as pd

from config.settings import SQL_MAX_RETRIES
from config.logging_config import get_logger
from ai.llm_client import LLMClient, LLMError
from ai.planner.conversation_context import ConversationContext, ConversationTurn
from ai.planner.query_understanding import QueryIntent, understand_query
from ai.schema.metadata_retrieval import RetrievedSchema, retrieve_relevant_schema
from ai.sql.sql_generator import GeneratedSQL, generate_sql, correct_sql
from ai.validation.sql_validator import ValidationResult, validate_sql
from ai.validation.result_validator import ResultValidation, validate_result
from database.queries.executor import QueryResult, run_readonly_query

log = get_logger(__name__)


@dataclass
class SQLAttempt:
    attempt_number: int
    sql: str
    is_correction: bool
    validation_errors: list[str] = field(default_factory=list)
    execution_error: str | None = None
    succeeded: bool = False


@dataclass
class QueryEngineResponse:
    question: str
    success: bool
    intent: QueryIntent | None = None
    matched_categories: list[str] = field(default_factory=list)
    tables_used: list[str] = field(default_factory=list)
    attempts: list[SQLAttempt] = field(default_factory=list)
    final_sql: str = ""
    dataframe: pd.DataFrame = field(default_factory=pd.DataFrame)
    row_count: int = 0
    truncated: bool = False
    result_warnings: list[str] = field(default_factory=list)
    error: str | None = None
    duration_ms: float = 0.0

    def result_summary(self) -> str:
        if not self.success:
            return "query failed"
        if self.dataframe.empty:
            return "no rows returned"
        if len(self.dataframe) == 1 and len(self.dataframe.columns) <= 2:
            # Single-row KPI-style answer — summarize the value(s) directly.
            row = self.dataframe.iloc[0]
            return "; ".join(f"{c}={row[c]}" for c in self.dataframe.columns)
        return f"{self.row_count} row(s) returned"


def answer_question(question: str, llm: LLMClient,
                     context: ConversationContext | None = None,
                     max_retries: int | None = None,
                     intent: QueryIntent | None = None) -> QueryEngineResponse:
    start = time.perf_counter()
    max_retries = SQL_MAX_RETRIES if max_retries is None else max_retries

    # Step 1: query understanding (skipped if the caller already has an
    # intent from a prior step, e.g. analytics/analysis_engine.py — saves
    # a redundant LLM call).
    if intent is None:
        intent = understand_query(question, llm, context)

    # Step 2: schema retrieval (narrowed by both keyword scoring AND
    # whatever categories the LLM's intent extraction surfaced)
    schema = retrieve_relevant_schema(question, extra_categories=intent.categories)
    allowed_tables = set(schema.tables.keys())

    attempts: list[SQLAttempt] = []
    last_sql = ""
    last_error = ""
    final_response: QueryEngineResponse | None = None

    for attempt_num in range(1, max_retries + 2):  # first attempt + N retries
        try:
            if attempt_num == 1:
                generated: GeneratedSQL = generate_sql(question, schema, llm, intent, context)
            else:
                generated = correct_sql(question, schema, last_sql, last_error, llm, attempt_num)
        except LLMError as exc:
            log.error("SQL generation failed on attempt %d: %s", attempt_num, exc)
            # str(exc) already reads as "LLM call failed: ..." (see
            # ai/llm_client.py) — don't re-prefix it here, or the user sees
            # a confusing "LLM call failed: LLM call failed: ..." message.
            final_response = _failure_response(question, intent, schema, attempts, start,
                                                error=str(exc))
            break

        record = SQLAttempt(attempt_number=attempt_num, sql=generated.sql,
                             is_correction=generated.is_correction)

        # Step 3: validate
        validation: ValidationResult = validate_sql(generated.sql, allowed_tables=allowed_tables)
        if not validation.is_valid:
            record.validation_errors = validation.errors
            attempts.append(record)
            last_sql = generated.sql
            last_error = "Validation failed: " + "; ".join(validation.errors)
            log.warning("Attempt %d failed validation: %s", attempt_num, last_error)
            continue

        # Step 4: execute (read-only role only)
        exec_result: QueryResult = run_readonly_query(validation.sanitized_sql)
        if not exec_result.success:
            record.execution_error = exec_result.error
            attempts.append(record)
            last_sql = validation.sanitized_sql
            last_error = exec_result.error or "unknown execution error"
            log.warning("Attempt %d failed execution: %s", attempt_num, last_error)
            continue

        # Success
        record.succeeded = True
        attempts.append(record)

        # Step 5: result validation
        result_validation: ResultValidation = validate_result(
            exec_result.dataframe, validation.sanitized_sql, truncated=exec_result.truncated
        )

        final_response = QueryEngineResponse(
            question=question,
            success=True,
            intent=intent,
            matched_categories=schema.matched_categories,
            tables_used=list(allowed_tables),
            attempts=attempts,
            final_sql=validation.sanitized_sql,
            dataframe=exec_result.dataframe,
            row_count=exec_result.row_count,
            truncated=exec_result.truncated,
            result_warnings=result_validation.warnings,
            duration_ms=round((time.perf_counter() - start) * 1000, 1),
        )
        break

    if final_response is None:
        final_response = _failure_response(question, intent, schema, attempts, start,
                                            error=f"All {len(attempts)} attempt(s) failed. Last error: {last_error}")

    if context is not None:
        context.add_turn(ConversationTurn(
            question=question,
            sql=final_response.final_sql,
            tables_used=final_response.tables_used,
            result_summary=final_response.result_summary(),
            row_count=final_response.row_count,
            success=final_response.success,
        ))

    return final_response


def _failure_response(question: str, intent: QueryIntent, schema: RetrievedSchema,
                       attempts: list[SQLAttempt], start: float, error: str) -> QueryEngineResponse:
    return QueryEngineResponse(
        question=question,
        success=False,
        intent=intent,
        matched_categories=schema.matched_categories,
        tables_used=list(schema.tables.keys()),
        attempts=attempts,
        error=error,
        duration_ms=round((time.perf_counter() - start) * 1000, 1),
    )
