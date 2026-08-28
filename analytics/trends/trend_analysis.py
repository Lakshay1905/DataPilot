"""
DataPilot :: Trend analysis (spec section 10 - Trend analysis, section 11's
"which regions had declining revenue" use case).

Operates on a time-indexed DataFrame (a date/period column + a numeric
metric column), typically the output of a query against v_monthly_revenue
or a GROUP BY ... order_month_start query. Pure pandas/numpy — no LLM
involvement, so every growth percentage is exactly reproducible from the
input data.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import stats as scipy_stats


@dataclass
class PeriodChange:
    period_label: str
    value: float
    prior_value: float | None
    change_abs: float | None
    change_pct: float | None


@dataclass
class TrendResult:
    metric_column: str
    period_column: str
    changes: list[PeriodChange] = field(default_factory=list)
    overall_direction: str = "flat"  # "increasing" / "decreasing" / "flat"
    overall_change_pct: float | None = None  # first period -> last period
    slope_per_period: float | None = None  # linear regression slope
    r_squared: float | None = None


def _sorted_series(df: pd.DataFrame, period_column: str, metric_column: str) -> pd.DataFrame:
    work = df[[period_column, metric_column]].copy()
    work[metric_column] = pd.to_numeric(work[metric_column], errors="coerce")
    work = work.dropna(subset=[metric_column]).sort_values(period_column)
    return work.reset_index(drop=True)


def period_over_period(df: pd.DataFrame, period_column: str, metric_column: str) -> TrendResult:
    """Period-over-period change (works for any granularity: month, quarter,
    year — whatever grain the caller's SQL already grouped by)."""
    work = _sorted_series(df, period_column, metric_column)
    changes: list[PeriodChange] = []
    prior_value = None
    for _, row in work.iterrows():
        value = float(row[metric_column])
        change_abs = None if prior_value is None else round(value - prior_value, 2)
        change_pct = None if not prior_value else round(100 * (value - prior_value) / prior_value, 2)
        changes.append(PeriodChange(
            period_label=str(row[period_column]), value=round(value, 2),
            prior_value=prior_value, change_abs=change_abs, change_pct=change_pct,
        ))
        prior_value = value

    result = TrendResult(metric_column=metric_column, period_column=period_column, changes=changes)
    if len(work) >= 2:
        first, last = float(work[metric_column].iloc[0]), float(work[metric_column].iloc[-1])
        result.overall_change_pct = round(100 * (last - first) / first, 2) if first else None

        x = np.arange(len(work))
        y = work[metric_column].to_numpy(dtype=float)
        slope, intercept, r_value, _, _ = scipy_stats.linregress(x, y)
        result.slope_per_period = round(float(slope), 4)
        result.r_squared = round(float(r_value) ** 2, 4)
        # Direction based on regression slope relative to the series' own scale,
        # not just first-vs-last (robust to a single noisy endpoint).
        scale = abs(y.mean()) if y.mean() else 1.0
        if abs(slope) / scale < 0.01:
            result.overall_direction = "flat"
        else:
            result.overall_direction = "increasing" if slope > 0 else "decreasing"
    return result


def moving_average(df: pd.DataFrame, period_column: str, metric_column: str,
                    window: int = 3) -> pd.DataFrame:
    """Adds a `{metric_column}_ma{window}` column. Returned frame is sorted
    by period_column (matches the pandas convention the caller likely
    expects for plotting)."""
    work = _sorted_series(df, period_column, metric_column)
    work[f"{metric_column}_ma{window}"] = work[metric_column].rolling(window=window, min_periods=1).mean().round(2)
    return work


def year_over_year(df: pd.DataFrame, year_column: str, period_within_year_column: str,
                    metric_column: str) -> pd.DataFrame:
    """Compares the same period (e.g. same month number) across different
    years. Returns a wide-ish frame: one row per period-within-year, with
    a column per year plus a YoY % change column for the most recent
    pair of years present."""
    work = df[[year_column, period_within_year_column, metric_column]].copy()
    work[metric_column] = pd.to_numeric(work[metric_column], errors="coerce")
    pivot = work.pivot_table(index=period_within_year_column, columns=year_column,
                              values=metric_column, aggfunc="sum")
    years = sorted(pivot.columns.tolist())
    if len(years) >= 2:
        latest, prior = years[-1], years[-2]
        pivot[f"yoy_change_pct_{prior}_to_{latest}"] = (
            100 * (pivot[latest] - pivot[prior]) / pivot[prior]
        ).round(2)
    return pivot.reset_index()


def growth_rate(start_value: float, end_value: float) -> float | None:
    """Simple helper: % growth from start_value to end_value."""
    if not start_value:
        return None
    return round(100 * (end_value - start_value) / start_value, 2)