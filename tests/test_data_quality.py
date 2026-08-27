"""Tests for pipelines/data_quality_checks.py.

These assert against the REAL Northwind dataset's actual known
characteristics (verified via direct SQL during development), so a
regression in the checks themselves — not just "does it run" — would
be caught.
"""
from pipelines.data_quality_checks import build_report


def test_report_has_all_sections():
    report = build_report()
    for key in ["row_counts", "null_counts", "orphaned_foreign_keys",
                "date_issues", "suspicious_values", "duplicates",
                "quality_score", "summary"]:
        assert key in report


def test_row_counts_match_known_dataset_size():
    report = build_report()
    assert report["row_counts"]["orders"] == 830
    assert report["row_counts"]["order_details"] == 2155
    assert report["row_counts"]["customers"] == 91


def test_no_orphaned_foreign_keys_because_db_enforces_constraints():
    report = build_report()
    assert report["orphaned_foreign_keys"] == []


def test_no_duplicate_order_lines():
    report = build_report()
    assert report["duplicates"] == []


def test_detects_known_null_ship_region_issue():
    report = build_report()
    ship_region_issue = next(
        (n for n in report["null_counts"] if n["table"] == "orders" and n["column"] == "ship_region"),
        None,
    )
    assert ship_region_issue is not None
    assert ship_region_issue["null_count"] == 507
    assert ship_region_issue["severity"] == "high"


def test_quality_score_in_valid_range():
    report = build_report()
    assert 0 <= report["quality_score"] <= 100


def test_no_suspicious_negative_values_in_clean_northwind_data():
    report = build_report()
    assert report["suspicious_values"] == []
