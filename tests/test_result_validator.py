"""Tests for ai/validation/result_validator.py."""
import pandas as pd

from ai.validation.result_validator import validate_result


def test_empty_dataframe_flagged_as_empty():
    r = validate_result(pd.DataFrame(), "SELECT * FROM orders WHERE 1=0")
    assert r.is_empty
    assert r.is_valid
    assert len(r.warnings) == 1


def test_clean_result_has_no_warnings():
    df = pd.DataFrame({"category": ["A", "B"], "revenue": [100.0, 200.0]})
    r = validate_result(df, "SELECT ...")
    assert r.warnings == []


def test_fully_null_column_flagged():
    df = pd.DataFrame({"category": ["A", "B"], "region": [None, None]})
    r = validate_result(df, "SELECT ...")
    assert any("region" in w and "entirely NULL" in w for w in r.warnings)


def test_partial_nulls_flagged_above_threshold():
    df = pd.DataFrame({"region": ["East"] * 90 + [None] * 10})
    r = validate_result(df, "SELECT ...")
    assert any("region" in w and "NULL" in w for w in r.warnings)


def test_small_null_fraction_not_flagged():
    df = pd.DataFrame({"region": ["East"] * 99 + [None]})
    r = validate_result(df, "SELECT ...")
    assert not any("region" in w for w in r.warnings)


def test_negative_revenue_flagged():
    df = pd.DataFrame({"total_revenue": [100.0, -50.0]})
    r = validate_result(df, "SELECT ...")
    assert any("negative" in w for w in r.warnings)


def test_negative_discount_not_flagged_as_anomaly():
    # discount is excluded since it's a legitimate small/edge-case metric name
    df = pd.DataFrame({"discount": [0.1, -0.05]})
    r = validate_result(df, "SELECT ...")
    assert not any("negative" in w for w in r.warnings)


def test_truncated_flag_produces_warning():
    df = pd.DataFrame({"a": [1, 2, 3]})
    r = validate_result(df, "SELECT ...", truncated=True)
    assert any("truncated" in w for w in r.warnings)
