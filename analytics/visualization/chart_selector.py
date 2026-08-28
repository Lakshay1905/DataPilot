"""
DataPilot :: Automatic visualization selection (spec section 12).

Chooses a chart type from the SHAPE of the query result and the
question's intent — never decorative, always answering the question:

  - time series (date/period column + one numeric metric)  -> line
  - category comparison (text column + one numeric metric)  -> bar
  - ranking (comparison + wants_ranking intent)               -> horizontal bar
  - single numeric column, many rows, no grouping               -> histogram
  - two numeric columns, no categorical column                    -> scatter
  - single row / single value                                       -> metric/KPI card
  - anything else (too many dimensions, non-numeric only, etc.)      -> table
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

DATE_LIKE_NAME_HINTS = ("date", "month", "year", "quarter", "period", "day", "week")


@dataclass
class ChartSpec:
    chart_type: str  # "line" | "bar" | "horizontal_bar" | "histogram" | "scatter" | "metric" | "table"
    x: str | None = None
    y: str | None = None
    color: str | None = None
    title: str = ""
    reason: str = ""
    metric_value: float | str | None = None  # populated only for chart_type == "metric"


def _numeric_columns(df: pd.DataFrame) -> list[str]:
    return list(df.select_dtypes(include="number").columns)


def _is_date_like(df: pd.DataFrame, col: str) -> bool:
    if pd.api.types.is_datetime64_any_dtype(df[col]):
        return True
    name = col.lower()
    return any(hint in name for hint in DATE_LIKE_NAME_HINTS)


def _categorical_columns(df: pd.DataFrame, exclude: set[str]) -> list[str]:
    return [
        c for c in df.columns
        if c not in exclude and (df[c].dtype == object or pd.api.types.is_string_dtype(df[c]))
    ]


def select_chart(df: pd.DataFrame, question: str = "", wants_ranking: bool = False,
                  wants_trend: bool = False, top_n: int | None = None) -> ChartSpec:
    if df is None or df.empty:
        return ChartSpec(chart_type="table", title="No data", reason="Empty result set.")

    numeric_cols = _numeric_columns(df)
    all_cols = list(df.columns)

    # --- single scalar value: KPI card ---
    if len(df) == 1 and len(all_cols) <= 2 and len(numeric_cols) >= 1:
        metric_col = numeric_cols[0]
        return ChartSpec(
            chart_type="metric", y=metric_col, title=metric_col.replace("_", " ").title(),
            metric_value=df.iloc[0][metric_col],
            reason="Single-row, single-metric result — best shown as a KPI card, not a chart.",
        )

    date_cols = [c for c in all_cols if _is_date_like(df, c)]
    cat_cols = _categorical_columns(df, exclude=set(date_cols))
    # Structural columns (year/month/quarter parts, already represented by a
    # date_col, or an id column) make poor Y-axis metrics even though
    # they're numeric — prefer genuine metric columns for Y.
    metric_cols = [c for c in numeric_cols if c not in date_cols and not c.endswith("_id")]
    metric_cols = metric_cols or numeric_cols  # fall back rather than end up with none
    # Prefer revenue/amount-style columns as the primary Y metric when several
    # numeric candidates exist (e.g. a monthly rollup with both order_count
    # and total_revenue) — revenue is what "how are we doing" questions mean.
    _PRIORITY = ("revenue", "amount", "total", "sum", "price", "sales")
    metric_cols = sorted(metric_cols, key=lambda c: 0 if any(p in c.lower() for p in _PRIORITY) else 1)

    # --- time series: a date-like column + at least one numeric metric ---
    if date_cols and metric_cols:
        x_col = date_cols[0]
        y_col = metric_cols[0]
        color_col = cat_cols[0] if cat_cols and df[cat_cols[0]].nunique() <= 8 else None
        return ChartSpec(
            chart_type="line", x=x_col, y=y_col, color=color_col,
            title=f"{y_col.replace('_', ' ').title()} over {x_col.replace('_', ' ').title()}",
            reason="Result has a time/period column and a numeric metric — trend over time.",
        )

    # --- ranking / category comparison: one categorical + one numeric ---
    if cat_cols and metric_cols:
        x_col = cat_cols[0]
        y_col = metric_cols[0]
        chart_type = "horizontal_bar" if (wants_ranking or top_n is not None or len(df) <= 15) else "bar"
        return ChartSpec(
            chart_type=chart_type, x=x_col, y=y_col,
            title=f"{y_col.replace('_', ' ').title()} by {x_col.replace('_', ' ').title()}",
            reason="Categorical dimension + numeric metric — comparison across categories.",
        )

    # --- distribution: one numeric column, many rows, nothing categorical ---
    if len(metric_cols) == 1 and not cat_cols and len(df) > 15:
        return ChartSpec(
            chart_type="histogram", x=metric_cols[0],
            title=f"Distribution of {metric_cols[0].replace('_', ' ').title()}",
            reason="Single numeric column across many rows — distribution shape matters.",
        )

    # --- relationship: two numeric columns, no meaningful category to group by ---
    if len(metric_cols) >= 2 and not cat_cols:
        return ChartSpec(
            chart_type="scatter", x=metric_cols[0], y=metric_cols[1],
            title=f"{metric_cols[1].replace('_', ' ').title()} vs {metric_cols[0].replace('_', ' ').title()}",
            reason="Two numeric columns with no grouping dimension — relationship between them.",
        )

    return ChartSpec(chart_type="table", title="Result",
                      reason="Result shape doesn't map cleanly to a chart type — showing as a table.")