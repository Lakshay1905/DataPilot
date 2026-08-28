"""Tests for ai/validation/sql_validator.py."""
from ai.validation.sql_validator import validate_sql

ALLOWED = {"v_order_line_items", "v_order_summary", "orders", "products", "customers"}


def test_valid_select_passes():
    r = validate_sql("SELECT * FROM v_order_line_items LIMIT 10", allowed_tables=ALLOWED)
    assert r.is_valid
    assert r.errors == []


def test_valid_cte_select_passes():
    sql = "WITH totals AS (SELECT category_name, SUM(revenue) r FROM v_order_line_items GROUP BY category_name) SELECT * FROM totals LIMIT 5"
    r = validate_sql(sql, allowed_tables=ALLOWED)
    assert r.is_valid


def test_rejects_delete():
    r = validate_sql("DELETE FROM orders", allowed_tables=ALLOWED)
    assert not r.is_valid
    assert any("DELETE" in e for e in r.errors)


def test_rejects_drop():
    r = validate_sql("DROP TABLE orders", allowed_tables=ALLOWED)
    assert not r.is_valid


def test_rejects_update():
    r = validate_sql("UPDATE orders SET freight = 0", allowed_tables=ALLOWED)
    assert not r.is_valid


def test_rejects_insert():
    r = validate_sql("INSERT INTO orders (order_id) VALUES (1)", allowed_tables=ALLOWED)
    assert not r.is_valid


def test_rejects_truncate():
    r = validate_sql("TRUNCATE orders", allowed_tables=ALLOWED)
    assert not r.is_valid


def test_rejects_alter():
    r = validate_sql("ALTER TABLE orders ADD COLUMN hacked INT", allowed_tables=ALLOWED)
    assert not r.is_valid


def test_rejects_multi_statement_injection():
    r = validate_sql("SELECT * FROM orders; DELETE FROM orders", allowed_tables=ALLOWED)
    assert not r.is_valid
    assert "Multiple SQL statements" in r.errors[0]


def test_rejects_data_modifying_cte():
    sql = "WITH t AS (DELETE FROM orders RETURNING *) SELECT * FROM t"
    r = validate_sql(sql, allowed_tables=ALLOWED)
    assert not r.is_valid


def test_rejects_unknown_table():
    r = validate_sql("SELECT * FROM secret_admin_table", allowed_tables=ALLOWED)
    assert not r.is_valid
    assert "secret_admin_table" in r.errors[0]


def test_rejects_hallucinated_table_even_if_similar_name():
    r = validate_sql("SELECT * FROM order_line_items", allowed_tables=ALLOWED)  # missing v_ prefix
    assert not r.is_valid


def test_auto_adds_limit_when_missing():
    r = validate_sql("SELECT * FROM orders", allowed_tables=ALLOWED)
    assert r.is_valid
    assert r.limit_auto_added is True
    assert "LIMIT" in r.sanitized_sql


def test_does_not_duplicate_existing_limit():
    r = validate_sql("SELECT * FROM orders LIMIT 25", allowed_tables=ALLOWED)
    assert r.is_valid
    assert r.limit_auto_added is False
    assert r.sanitized_sql.count("LIMIT") == 1 or r.sanitized_sql.upper().count("LIMIT") == 1


def test_empty_sql_is_invalid():
    r = validate_sql("", allowed_tables=ALLOWED)
    assert not r.is_valid


def test_referenced_tables_extracted_correctly():
    r = validate_sql(
        "SELECT o.order_id FROM orders o JOIN customers c ON o.customer_id = c.customer_id",
        allowed_tables=ALLOWED,
    )
    assert r.is_valid
    assert set(r.referenced_tables) == {"orders", "customers"}


def test_no_allowed_tables_restriction_when_none_passed():
    # allowed_tables=None means "don't restrict" (used in ad-hoc/manual contexts)
    r = validate_sql("SELECT * FROM anything_at_all", allowed_tables=None)
    assert r.is_valid
