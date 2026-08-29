"""Tests for ai/insights/data_quality_notes.py.

Runs against the REAL cached data_quality_report.json and
schema_metadata.json (both regenerated fresh by the pipeline fixture
below) so the caveats reflect actual, current data characteristics,
not fabricated test fixtures.
"""
import pytest

from pipelines.data_quality_checks import save_report
from ai.schema.metadata_extractor import save_metadata
from ai.insights.data_quality_notes import null_column_caveats, incomplete_final_period_caveat


@pytest.fixture(scope="module", autouse=True)
def ensure_reports_exist():
    save_report()
    save_metadata()


def test_null_column_caveat_triggered_for_ship_region():
    caveats = null_column_caveats(
        "SELECT ship_region, SUM(revenue) FROM v_order_line_items GROUP BY ship_region",
        ["ship_region", "revenue"],
    )
    assert any("ship_region" in c for c in caveats)
    assert any("%" in c for c in caveats)


def test_null_column_caveat_not_triggered_for_clean_columns():
    caveats = null_column_caveats(
        "SELECT category_name, SUM(revenue) FROM v_order_line_items GROUP BY category_name",
        ["category_name", "revenue"],
    )
    assert caveats == []


def test_null_column_caveat_checks_result_columns_too():
    # column present in result but not in SQL text verbatim (e.g. via SELECT *)
    caveats = null_column_caveats("SELECT * FROM orders", ["order_id", "ship_region"])
    assert any("ship_region" in c for c in caveats)


def test_incomplete_final_period_detected_for_partial_month():
    # Known dataset fact: max order_date is 1998-05-06, so May 1998 is partial.
    caveats = incomplete_final_period_caveat(["1998-03-01", "1998-04-01", "1998-05-01"])
    assert caveats is not None
    assert "INCOMPLETE" in caveats
    assert "1998-05" in caveats


def test_no_incomplete_period_caveat_for_fully_complete_months():
    caveats = incomplete_final_period_caveat(["1997-01-01", "1997-02-01"])
    assert caveats is None


def test_incomplete_final_period_handles_empty_list():
    assert incomplete_final_period_caveat([]) is None


def test_incomplete_final_period_handles_non_date_labels_gracefully():
    # e.g. a categorical period label rather than a real date — should not crash
    assert incomplete_final_period_caveat(["Q1", "Q2"]) is None
