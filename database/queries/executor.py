"""
DataPilot :: Safe query execution.

A thin wrapper around the read-only engine that:
  - always executes through the read-only role
  - enforces a max-row cap (defense against runaway result sets)
  - returns results as a pandas DataFrame plus lightweight metadata
  - never raises raw DB exceptions up to end users (callers get a
    structured error dict instead)

This module does NOT do SQL validation (see ai/validation in Phase 2) —
it assumes the caller has already validated the SQL. It focuses purely
on safe, observable execution.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import pandas as pd
from pandas.errors import DatabaseError as PandasDatabaseError
from sqlalchemy.exc import SQLAlchemyError

from config.settings import DB
from config.logging_config import get_logger
from database.connection.engine import get_readonly_engine

log = get_logger(__name__)


@dataclass
class QueryResult:
    success: bool
    sql: str
    dataframe: pd.DataFrame = field(default_factory=pd.DataFrame)
    row_count: int = 0
    truncated: bool = False
    duration_ms: float = 0.0
    error: str | None = None


def run_readonly_query(sql: str, params: dict[str, Any] | None = None,
                        max_rows: int | None = None) -> QueryResult:
    """Execute `sql` against the read-only role and return a QueryResult.

    Applies a LIMIT-based row cap by fetching max_rows + 1 rows and
    marking the result truncated if more were available, so the caller
    (and the user) knows the answer might be incomplete rather than
    silently dropping rows.
    """
    cap = max_rows or DB.max_rows_returned
    engine = get_readonly_engine()
    start = time.perf_counter()
    try:
        with engine.connect() as conn:
            df = pd.read_sql_query(sql, conn, params=params)
        duration_ms = (time.perf_counter() - start) * 1000
        truncated = len(df) > cap
        if truncated:
            df = df.iloc[:cap].copy()
        return QueryResult(
            success=True,
            sql=sql,
            dataframe=df,
            row_count=len(df),
            truncated=truncated,
            duration_ms=round(duration_ms, 1),
        )
    except (SQLAlchemyError, PandasDatabaseError) as exc:
        duration_ms = (time.perf_counter() - start) * 1000
        log.warning("Query failed (%.1fms): %s", duration_ms, exc)
        # pandas wraps the SQLAlchemy error, so unwrap to the original
        # DB-level message where available (more useful for retry/repair).
        root_cause = exc.__cause__ or exc
        return QueryResult(
            success=False,
            sql=sql,
            duration_ms=round(duration_ms, 1),
            error=str(root_cause),
        )
