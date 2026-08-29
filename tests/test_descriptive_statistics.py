"""Tests for analytics/statistics/descriptive.py."""
import pandas as pd
import pytest

from analytics.statistics.descriptive import describe_column, rank_and_contribute, correlation


def test_describe_column_basic_stats():
    df = pd.DataFrame({"revenue": [10, 20, 30, 40, 50]})
    stats = describe_column(df, "revenue")
    assert stats.count == 5
    assert stats.mean == 30
    assert stats.median == 30
    assert stats.min == 10
    assert stats.max == 50
    assert stats.sum == 150


def test_describe_column_handles_nulls():
    df = pd.DataFrame({"revenue": [10, None, 30]})
    stats = describe_column(df, "revenue")
    assert stats.count == 2
    assert stats.null_count == 1


def test_describe_column_all_null_returns_zero_count():
    df = pd.DataFrame({"revenue": [None, None]})
    stats = describe_column(df, "revenue")
    assert stats.count == 0
    assert stats.mean is None


def test_describe_column_missing_column_raises():
    df = pd.DataFrame({"a": [1, 2]})
    with pytest.raises(ValueError):
        describe_column(df, "nonexistent")


def test_rank_and_contribute_shares_sum_to_100():
    df = pd.DataFrame({"product": ["A", "B", "C"], "revenue": [50, 30, 20]})
    result = rank_and_contribute(df, "product", "revenue")
    assert result.total == 100
    shares = sum(item.share_pct for item in result.items)
    assert abs(shares - 100) < 0.01
    assert result.items[0].label == "A"
    assert result.items[0].share_pct == 50.0


def test_rank_and_contribute_top_n_limits_items_but_not_total():
    df = pd.DataFrame({"product": ["A", "B", "C", "D"], "revenue": [40, 30, 20, 10]})
    result = rank_and_contribute(df, "product", "revenue", top_n=2)
    assert len(result.items) == 2
    assert result.total == 100  # total reflects ALL rows, not just top_n
    assert result.items[0].label == "A"
    assert result.items[0].share_pct == 40.0


def test_rank_and_contribute_ascending():
    df = pd.DataFrame({"product": ["A", "B", "C"], "revenue": [50, 30, 20]})
    result = rank_and_contribute(df, "product", "revenue", ascending=True)
    assert result.items[0].label == "C"


def test_correlation_perfect_positive():
    df = pd.DataFrame({"x": [1, 2, 3, 4, 5], "y": [2, 4, 6, 8, 10]})
    result = correlation(df, "x", "y")
    assert result.pearson_r == 1.0
    assert result.strength == "strong"


def test_correlation_no_relationship():
    df = pd.DataFrame({"x": [1, 2, 3, 4], "y": [5, 5, 5, 5]})
    result = correlation(df, "x", "y")
    # constant y -> undefined correlation, should not crash, returns 0.0
    assert result.pearson_r == 0.0


def test_correlation_insufficient_data():
    df = pd.DataFrame({"x": [1], "y": [1]})
    result = correlation(df, "x", "y")
    assert result.strength == "insufficient data"
