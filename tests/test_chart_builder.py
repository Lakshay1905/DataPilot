"""Tests for analytics/visualization/chart_builder.py."""
import pandas as pd
import plotly.graph_objects as go

from analytics.visualization.chart_selector import ChartSpec
from analytics.visualization.chart_builder import build_figure


def test_line_chart_builds_figure():
    df = pd.DataFrame({"month": ["2024-01", "2024-02"], "revenue": [100, 110]})
    spec = ChartSpec(chart_type="line", x="month", y="revenue", title="Revenue")
    fig = build_figure(df, spec)
    assert isinstance(fig, go.Figure)


def test_bar_chart_builds_figure():
    df = pd.DataFrame({"category": ["A", "B"], "revenue": [100, 200]})
    spec = ChartSpec(chart_type="bar", x="category", y="revenue", title="Revenue")
    fig = build_figure(df, spec)
    assert isinstance(fig, go.Figure)


def test_horizontal_bar_chart_builds_figure():
    df = pd.DataFrame({"product": ["A", "B", "C"], "revenue": [300, 100, 200]})
    spec = ChartSpec(chart_type="horizontal_bar", x="product", y="revenue", title="Top products")
    fig = build_figure(df, spec)
    assert isinstance(fig, go.Figure)


def test_histogram_builds_figure():
    df = pd.DataFrame({"unit_price": list(range(20))})
    spec = ChartSpec(chart_type="histogram", x="unit_price", title="Distribution")
    fig = build_figure(df, spec)
    assert isinstance(fig, go.Figure)


def test_scatter_builds_figure():
    df = pd.DataFrame({"unit_price": [10, 20], "units_in_stock": [5, 15]})
    spec = ChartSpec(chart_type="scatter", x="unit_price", y="units_in_stock", title="Relationship")
    fig = build_figure(df, spec)
    assert isinstance(fig, go.Figure)


def test_metric_returns_none_not_a_chart():
    df = pd.DataFrame({"total_revenue": [1000.0]})
    spec = ChartSpec(chart_type="metric", y="total_revenue", metric_value=1000.0)
    fig = build_figure(df, spec)
    assert fig is None


def test_table_returns_none_not_a_chart():
    df = pd.DataFrame({"a": ["x"], "b": ["y"], "c": ["z"]})
    spec = ChartSpec(chart_type="table")
    fig = build_figure(df, spec)
    assert fig is None


def test_unknown_chart_type_returns_none():
    df = pd.DataFrame({"a": [1]})
    spec = ChartSpec(chart_type="not_a_real_chart_type")
    fig = build_figure(df, spec)
    assert fig is None


def test_figure_has_title_applied():
    df = pd.DataFrame({"category": ["A", "B"], "revenue": [1, 2]})
    spec = ChartSpec(chart_type="bar", x="category", y="revenue", title="My Custom Title")
    fig = build_figure(df, spec)
    assert fig.layout.title.text == "My Custom Title"
