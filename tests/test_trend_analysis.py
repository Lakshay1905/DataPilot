"""Tests for analytics/trends/trend_analysis.py."""
import pandas as pd

from analytics.trends.trend_analysis import period_over_period, moving_average, year_over_year, growth_rate


def test_period_over_period_computes_pct_change():
    df = pd.DataFrame({"month": ["2024-01", "2024-02", "2024-03"], "revenue": [100, 110, 121]})
    result = period_over_period(df, "month", "revenue")
    assert result.changes[0].change_pct is None  # first period has no prior
    assert result.changes[1].change_pct == 10.0
    assert result.changes[2].change_pct == 10.0


def test_period_over_period_detects_increasing_trend():
    df = pd.DataFrame({"month": range(6), "revenue": [100, 120, 140, 160, 180, 200]})
    result = period_over_period(df, "month", "revenue")
    assert result.overall_direction == "increasing"
    assert result.overall_change_pct == 100.0
    assert result.r_squared > 0.9  # perfectly linear


def test_period_over_period_detects_decreasing_trend():
    df = pd.DataFrame({"month": range(5), "revenue": [200, 150, 100, 50, 10]})
    result = period_over_period(df, "month", "revenue")
    assert result.overall_direction == "decreasing"


def test_period_over_period_detects_flat_trend():
    df = pd.DataFrame({"month": range(5), "revenue": [100, 101, 99, 100, 100]})
    result = period_over_period(df, "month", "revenue")
    assert result.overall_direction == "flat"


def test_period_over_period_sorts_by_period():
    df = pd.DataFrame({"month": ["2024-03", "2024-01", "2024-02"], "revenue": [121, 100, 110]})
    result = period_over_period(df, "month", "revenue")
    assert [c.period_label for c in result.changes] == ["2024-01", "2024-02", "2024-03"]


def test_moving_average_column_added():
    df = pd.DataFrame({"month": range(5), "revenue": [10, 20, 30, 40, 50]})
    result = moving_average(df, "month", "revenue", window=2)
    assert "revenue_ma2" in result.columns
    assert result["revenue_ma2"].iloc[1] == 15.0  # avg(10,20)


def test_year_over_year_pivot_and_change():
    df = pd.DataFrame({
        "year": [2023, 2023, 2024, 2024],
        "month": [1, 2, 1, 2],
        "revenue": [100, 100, 150, 100],
    })
    result = year_over_year(df, "year", "month", "revenue")
    assert "yoy_change_pct_2023_to_2024" in result.columns
    jan_row = result[result["month"] == 1].iloc[0]
    assert jan_row["yoy_change_pct_2023_to_2024"] == 50.0


def test_growth_rate_basic():
    assert growth_rate(100, 150) == 50.0
    assert growth_rate(100, 50) == -50.0


def test_growth_rate_zero_start_returns_none():
    assert growth_rate(0, 100) is None
