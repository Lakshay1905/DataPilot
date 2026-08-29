"""Tests for analytics/visualization/chart_selector.py."""
import pandas as pd

from analytics.visualization.chart_selector import select_chart


def test_empty_dataframe_returns_table():
    spec = select_chart(pd.DataFrame())
    assert spec.chart_type == "table"


def test_single_scalar_returns_metric_card():
    df = pd.DataFrame({"total_revenue": [1500000.0]})
    spec = select_chart(df)
    assert spec.chart_type == "metric"
    assert spec.metric_value == 1500000.0


def test_time_series_returns_line_chart():
    df = pd.DataFrame({"order_month_start": ["2024-01-01", "2024-02-01"], "total_revenue": [100, 110]})
    spec = select_chart(df)
    assert spec.chart_type == "line"
    assert spec.x == "order_month_start"
    assert spec.y == "total_revenue"


def test_time_series_prefers_revenue_over_structural_numeric_columns():
    df = pd.DataFrame({
        "order_month_start": ["2024-01-01", "2024-02-01"],
        "order_year": [2024, 2024],
        "total_revenue": [100, 110],
    })
    spec = select_chart(df)
    assert spec.chart_type == "line"
    assert spec.y == "total_revenue"  # not order_year, despite being first numeric col


def test_category_comparison_returns_bar_or_horizontal_bar():
    df = pd.DataFrame({"category": ["A", "B", "C"], "revenue": [100, 200, 150]})
    spec = select_chart(df)
    assert spec.chart_type in ("bar", "horizontal_bar")
    assert spec.x == "category"
    assert spec.y == "revenue"


def test_ranking_intent_forces_horizontal_bar():
    df = pd.DataFrame({"product": [f"P{i}" for i in range(20)], "revenue": list(range(20))})
    spec = select_chart(df, wants_ranking=True, top_n=5)
    assert spec.chart_type == "horizontal_bar"


def test_distribution_returns_histogram():
    df = pd.DataFrame({"unit_price": list(range(50))})
    spec = select_chart(df)
    assert spec.chart_type == "histogram"


def test_relationship_returns_scatter():
    df = pd.DataFrame({"unit_price": [10, 20, 30], "units_in_stock": [5, 15, 25]})
    spec = select_chart(df)
    assert spec.chart_type == "scatter"


def test_unclear_shape_falls_back_to_table():
    df = pd.DataFrame({"a": ["x", "y"], "b": ["p", "q"], "c": ["m", "n"]})
    spec = select_chart(df)
    assert spec.chart_type == "table"


def test_chart_has_a_title_and_reason():
    df = pd.DataFrame({"category": ["A", "B"], "revenue": [1, 2]})
    spec = select_chart(df)
    assert spec.title
    assert spec.reason
