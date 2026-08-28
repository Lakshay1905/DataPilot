"""
DataPilot :: SQL validation & safety (spec section 8).

NEVER execute LLM-generated SQL without passing it through here first.
This module has zero dependency on any LLM — it's pure, deterministic
validation so its behavior is fully unit-testable and can't be talked
out of rejecting something by clever prompting.

Checks, in order:
  1. Exactly one statement (rejects `SELECT 1; DROP TABLE orders`-style
     injection, using sqlparse.split so semicolons inside string
     literals don't cause false positives).
  2. Statement type must be SELECT (sqlparse also classifies `WITH ...
     SELECT` CTEs as SELECT, which is what we want).
  3. No forbidden keyword appears ANYWHERE in the statement (defense in
     depth beyond #2 — catches things like a data-modifying CTE).
  4. Every table/view referenced actually exists in the provided schema
     (prevents hallucinated table names from reaching Postgres as a
     confusing error, and prevents access to tables outside what was
     retrieved for this question).
  5. A LIMIT clause is enforced — appended automatically if the model
     didn't include one.

This is a second, independent layer of defense on top of the read-only
DB role (database/schema/04_readonly_role.sql) which physically cannot
execute DML/DDL regardless of what this validator does.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import sqlparse

from config.settings import DB

FORBIDDEN_KEYWORDS = {
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "TRUNCATE", "CREATE",
    "GRANT", "REVOKE", "COPY", "CALL", "EXECUTE", "MERGE", "REPLACE",
    "VACUUM", "REINDEX", "LOCK", "LISTEN", "NOTIFY", "SET",
}

_TABLE_REF_RE = re.compile(
    r"\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*(?:\.[a-zA-Z_][a-zA-Z0-9_]*)?)",
    re.IGNORECASE,
)
_LIMIT_RE = re.compile(r"\bLIMIT\s+\d+", re.IGNORECASE)
_WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CTE_NAME_RE = re.compile(
    r"(?:\bWITH\s+|,\s*)([a-zA-Z_][a-zA-Z0-9_]*)\s+AS\s*\(",
    re.IGNORECASE,
)

# Reserved words / CTE aliases that _TABLE_REF_RE may pick up but aren't
# real schema objects — filtered out before the "unknown table" check.
_SQL_NOISE_WORDS = {"select", "as", "on", "where"}


@dataclass
class ValidationResult:
    is_valid: bool
    sanitized_sql: str = ""
    errors: list[str] = field(default_factory=list)
    referenced_tables: list[str] = field(default_factory=list)
    limit_auto_added: bool = False


def _extract_referenced_tables(sql: str) -> list[str]:
    matches = _TABLE_REF_RE.findall(sql)
    tables = []
    for m in matches:
        name = m.split(".")[-1].strip('"').lower()
        if name not in _SQL_NOISE_WORDS and name not in tables:
            tables.append(name)
    return tables


def _extract_cte_names(sql: str) -> set[str]:
    """CTE aliases (WITH foo AS (...), bar AS (...)) are not real schema
    objects and must not be flagged as unknown tables when referenced
    later in the query."""
    return {m.lower() for m in _CTE_NAME_RE.findall(sql)}


def _find_forbidden_keywords(sql: str) -> list[str]:
    tokens = {w.upper() for w in _WORD_RE.findall(sql)}
    return sorted(tokens & FORBIDDEN_KEYWORDS)


def validate_sql(sql: str, allowed_tables: set[str] | None = None,
                  default_limit: int | None = None) -> ValidationResult:
    errors: list[str] = []
    sql = (sql or "").strip()

    if not sql:
        return ValidationResult(is_valid=False, errors=["Generated SQL is empty."])

    # --- 1. exactly one statement ---
    statements = [s for s in sqlparse.split(sql) if s.strip()]
    if len(statements) == 0:
        return ValidationResult(is_valid=False, errors=["No SQL statement found."])
    if len(statements) > 1:
        return ValidationResult(
            is_valid=False,
            errors=[f"Multiple SQL statements are not allowed ({len(statements)} found). "
                    "Only a single SELECT statement is permitted."],
        )
    single_sql = statements[0].strip().rstrip(";").strip()

    # --- 2. must be a SELECT (sqlparse classifies `WITH ... SELECT` as SELECT too) ---
    parsed = sqlparse.parse(single_sql)
    stmt_type = parsed[0].get_type() if parsed else "UNKNOWN"
    if stmt_type != "SELECT":
        errors.append(f"Only read-only SELECT statements are allowed (got statement type: {stmt_type}).")

    # --- 3. forbidden keywords anywhere in the statement ---
    forbidden_found = _find_forbidden_keywords(single_sql)
    if forbidden_found:
        errors.append(f"Statement contains disallowed keyword(s): {', '.join(forbidden_found)}.")

    if errors:
        return ValidationResult(is_valid=False, errors=errors, sanitized_sql=single_sql)

    # --- 4. referenced tables must exist in the provided schema (CTE aliases exempted) ---
    referenced = _extract_referenced_tables(single_sql)
    if allowed_tables is not None:
        cte_names = _extract_cte_names(single_sql)
        allowed_lower = {t.lower() for t in allowed_tables} | cte_names
        unknown = [t for t in referenced if t not in allowed_lower]
        if unknown:
            errors.append(
                f"Query references table(s) not present in the known schema: "
                f"{', '.join(unknown)}. Known tables: {', '.join(sorted(allowed_lower))}."
            )
            return ValidationResult(is_valid=False, errors=errors,
                                     sanitized_sql=single_sql, referenced_tables=referenced)

    # --- 5. enforce LIMIT ---
    limit_added = False
    cap = default_limit or DB.default_query_limit
    if not _LIMIT_RE.search(single_sql):
        single_sql = f"{single_sql}\nLIMIT {cap}"
        limit_added = True

    return ValidationResult(
        is_valid=True,
        sanitized_sql=single_sql,
        errors=[],
        referenced_tables=referenced,
        limit_auto_added=limit_added,
    )
