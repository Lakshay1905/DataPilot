"""Tests for database/queries/executor.py."""
from database.queries.executor import run_readonly_query


def test_simple_select_succeeds():
    result = run_readonly_query("SELECT * FROM categories ORDER BY category_id")
    assert result.success
    assert result.row_count == 8
    assert not result.truncated
    assert "category_name" in result.dataframe.columns


def test_aggregate_query_matches_expected_view_grain():
    result = run_readonly_query(
        "SELECT category_name, SUM(revenue) AS total_revenue "
        "FROM v_order_line_items GROUP BY category_name ORDER BY total_revenue DESC"
    )
    assert result.success
    assert result.row_count == 8  # 8 categories in Northwind
    assert result.dataframe["total_revenue"].sum() > 0


def test_invalid_sql_returns_structured_error_not_exception():
    result = run_readonly_query("SELECT * FROM this_table_does_not_exist")
    assert result.success is False
    assert result.error is not None
    assert result.dataframe.empty


def test_row_cap_truncates_and_flags_truncation():
    result = run_readonly_query("SELECT * FROM order_details", max_rows=10)
    assert result.success
    assert result.row_count == 10
    assert result.truncated is True


def test_write_statement_fails_safely():
    result = run_readonly_query("DELETE FROM orders WHERE order_id = 10248")
    assert result.success is False
    assert result.error is not None
