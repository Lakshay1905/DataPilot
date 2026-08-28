"""
DataPilot :: Result validation (spec section 9).

A successful SQL execution doesn't mean the answer is trustworthy. This
module runs cheap, deterministic sanity checks on the returned DataFrame
and produces human-readable warnings that get surfaced to the user
alongside the answer (spec section 14's "this analysis excludes 3.2% of
transactions..." pattern starts here).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass
class ResultValidation:
    is_valid: bool = True
    warnings: list[str] = field(default_factory=list)
    is_empty: bool = False


def validate_result(df: pd.DataFrame, sql: str, truncated: bool = False) -> ResultValidation:
    warnings: list[str] = []

    if df.empty:
        return ResultValidation(
            is_valid=True,  # empty is a valid (if unhelpful) answer, not an error
            is_empty=True,
            warnings=["The query returned no rows. This may mean the filters in the "
                      "question don't match any data (e.g. a date range or category "
                      "that doesn't exist), or the answer is genuinely zero."],
        )

    # Columns that are entirely null are almost always a sign the SQL
    # joined to something that didn't match, not a genuine "all missing" fact.
    fully_null_cols = [c for c in df.columns if df[c].isna().all()]
    if fully_null_cols:
        warnings.append(
            f"Column(s) {', '.join(fully_null_cols)} are entirely NULL in the result — "
            "this often indicates a join that didn't find a match rather than a real data value."
        )

    # Partial nulls on columns that look numeric/metric-like are worth flagging
    # since they'd silently skew any SUM/AVG performed downstream.
    for col in df.columns:
        if col in fully_null_cols:
            continue
        null_frac = df[col].isna().mean()
        if 0 < null_frac and null_frac >= 0.05:
            warnings.append(
                f"Column '{col}' is {null_frac:.0%} NULL in the result — "
                "aggregations over this column may be understated."
            )

    numeric_cols = df.select_dtypes(include="number").columns
    for col in numeric_cols:
        if (df[col] < 0).any() and col.lower() not in {"discount", "growth", "growth_rate", "change", "change_pct"}:
            warnings.append(
                f"Column '{col}' contains negative values, which is unusual for a "
                "quantity/price/revenue-style metric — double check this is expected."
            )

    if truncated:
        warnings.append(
            f"The result was truncated to the row limit. The answer reflects only "
            f"the first {len(df)} rows returned, not the full result set."
        )

    return ResultValidation(is_valid=True, warnings=warnings, is_empty=False)
