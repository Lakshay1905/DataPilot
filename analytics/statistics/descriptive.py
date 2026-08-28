"""
DataPilot :: Descriptive statistics (spec section 10).

Pure pandas/numpy computations over a query result DataFrame. Every
number these functions return is directly traceable to the executed SQL
result — nothing here is estimated or invented. This is deliberately the
ONLY place numbers get computed; ai/insights/insight_generator.py is only
allowed to narrate numbers that came from here (or from analytics/trends).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass
class DescriptiveStats:
    column: str
    count: int
    mean: float | None = None
    median: float | None = None
    std: float | None = None
    min: float | None = None
    max: float | None = None
    p25: float | None = None
    p75: float | None = None
    sum: float | None = None
    null_count: int = 0

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


def describe_column(df: pd.DataFrame, column: str) -> DescriptiveStats:
    if column not in df.columns:
        raise ValueError(f"Column '{column}' not found in DataFrame (have: {list(df.columns)})")
    series = pd.to_numeric(df[column], errors="coerce")
    valid = series.dropna()
    if valid.empty:
        return DescriptiveStats(column=column, count=0, null_count=int(series.isna().sum()))
    return DescriptiveStats(
        column=column,
        count=int(valid.count()),
        mean=round(float(valid.mean()), 4),
        median=round(float(valid.median()), 4),
        std=round(float(valid.std()), 4) if len(valid) > 1 else 0.0,
        min=round(float(valid.min()), 4),
        max=round(float(valid.max()), 4),
        p25=round(float(valid.quantile(0.25)), 4),
        p75=round(float(valid.quantile(0.75)), 4),
        sum=round(float(valid.sum()), 4),
        null_count=int(series.isna().sum()),
    )


@dataclass
class RankedItem:
    label: str
    value: float
    share_pct: float  # this item's share of the total, as a percentage


@dataclass
class RankingResult:
    metric_column: str
    label_column: str
    total: float
    items: list[RankedItem] = field(default_factory=list)


def rank_and_contribute(df: pd.DataFrame, label_column: str, metric_column: str,
                         top_n: int | None = None, ascending: bool = False) -> RankingResult:
    """Rank rows by `metric_column` and compute each row's percentage
    contribution to the total — the exact computation behind statements
    like "Product A contributed 18.4% of total revenue"."""
    if label_column not in df.columns or metric_column not in df.columns:
        raise ValueError(f"Columns '{label_column}'/'{metric_column}' not found (have: {list(df.columns)})")

    work = df[[label_column, metric_column]].copy()
    work[metric_column] = pd.to_numeric(work[metric_column], errors="coerce")
    work = work.dropna(subset=[metric_column])
    total = float(work[metric_column].sum())

    work = work.sort_values(metric_column, ascending=ascending)
    if top_n:
        work = work.head(top_n)

    items = [
        RankedItem(
            label=str(row[label_column]),
            value=round(float(row[metric_column]), 2),
            share_pct=round(100 * float(row[metric_column]) / total, 2) if total else 0.0,
        )
        for _, row in work.iterrows()
    ]
    return RankingResult(metric_column=metric_column, label_column=label_column, total=round(total, 2), items=items)


@dataclass
class CorrelationResult:
    column_x: str
    column_y: str
    pearson_r: float
    n: int
    strength: str  # human-readable: "weak"/"moderate"/"strong"


def correlation(df: pd.DataFrame, column_x: str, column_y: str) -> CorrelationResult:
    x = pd.to_numeric(df[column_x], errors="coerce")
    y = pd.to_numeric(df[column_y], errors="coerce")
    paired = pd.DataFrame({"x": x, "y": y}).dropna()
    if len(paired) < 2 or paired["x"].std() == 0 or paired["y"].std() == 0:
        # constant series -> correlation undefined; avoid numpy's divide-by-zero warning
        return CorrelationResult(column_x=column_x, column_y=column_y, pearson_r=0.0,
                                  n=len(paired), strength="insufficient data" if len(paired) < 2 else "weak")
    r = float(np.corrcoef(paired["x"], paired["y"])[0, 1])
    r = 0.0 if np.isnan(r) else round(r, 4)
    abs_r = abs(r)
    strength = "strong" if abs_r >= 0.7 else "moderate" if abs_r >= 0.3 else "weak"
    return CorrelationResult(column_x=column_x, column_y=column_y, pearson_r=r, n=len(paired), strength=strength)