"""
DataPilot :: Data quality analysis (Phase 1).

Runs a fixed battery of checks against the loaded database and writes a
JSON report to data/processed/data_quality_report.json. This report is
what powers the "Data Quality" UI page (Phase 4) and the inline warnings
Phase 3's insight generator attaches to answers (e.g. "this excludes 3%
of rows because X was missing").

Checks performed:
  - null counts on business-critical columns
  - duplicate primary-key-equivalent rows (sanity check; PKs already
    prevent true duplicates, so this also checks near-duplicate orders)
  - orphaned foreign keys (rows whose FK points at nothing)
  - invalid / out-of-order dates (shipped before ordered, etc.)
  - suspicious numeric values (negative price/quantity, discount outside 0-1)
  - per-table row counts and overall completeness score

Run directly: `python -m pipelines.data_quality_checks`
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text

from config.settings import DATA_QUALITY_REPORT_PATH
from config.logging_config import get_logger
from database.connection.engine import get_app_engine

log = get_logger(__name__)


def _scalar(conn, sql: str) -> Any:
    return conn.execute(text(sql)).scalar_one()


def check_null_counts(conn) -> list[dict[str, Any]]:
    """Null counts on columns that matter for analysis (would silently
    skew aggregations or exclude rows from groupings if ignored)."""
    targets = [
        ("orders", "customer_id"),
        ("orders", "employee_id"),
        ("orders", "shipped_date"),
        ("orders", "ship_region"),
        ("orders", "ship_country"),
        ("customers", "region"),
        ("products", "category_id"),
        ("products", "supplier_id"),
        ("products", "unit_price"),
        ("order_details", "discount"),
    ]
    results = []
    total_orders = _scalar(conn, "SELECT COUNT(*) FROM orders")
    total_products = _scalar(conn, "SELECT COUNT(*) FROM products")
    total_customers = _scalar(conn, "SELECT COUNT(*) FROM customers")
    table_totals = {"orders": total_orders, "products": total_products,
                     "customers": total_customers, "order_details":
                     _scalar(conn, "SELECT COUNT(*) FROM order_details")}

    for table, column in targets:
        null_count = _scalar(conn, f"SELECT COUNT(*) FROM {table} WHERE {column} IS NULL")
        total = table_totals[table]
        pct = round(100 * null_count / total, 2) if total else 0.0
        if null_count > 0:
            results.append({
                "table": table,
                "column": column,
                "null_count": null_count,
                "total_rows": total,
                "null_pct": pct,
                "severity": "high" if pct > 10 else ("medium" if pct > 1 else "low"),
            })
    return results


def check_orphaned_foreign_keys(conn) -> list[dict[str, Any]]:
    """Rows whose FK column is non-null but references a row that doesn't
    exist. True FK constraints prevent this going forward, but it's a
    cheap and worthwhile sanity check for any dataset."""
    checks = [
        ("orders", "customer_id", "customers", "customer_id"),
        ("orders", "employee_id", "employees", "employee_id"),
        ("order_details", "order_id", "orders", "order_id"),
        ("order_details", "product_id", "products", "product_id"),
        ("products", "category_id", "categories", "category_id"),
        ("products", "supplier_id", "suppliers", "supplier_id"),
    ]
    results = []
    for child_table, child_col, parent_table, parent_col in checks:
        sql = f"""
            SELECT COUNT(*) FROM {child_table} c
            WHERE c.{child_col} IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM {parent_table} p WHERE p.{parent_col} = c.{child_col}
              )
        """
        orphans = _scalar(conn, sql)
        if orphans > 0:
            results.append({
                "child_table": child_table, "child_column": child_col,
                "parent_table": parent_table, "orphan_count": orphans,
            })
    return results


def check_invalid_dates(conn) -> list[dict[str, Any]]:
    issues = []
    shipped_before_ordered = _scalar(conn, """
        SELECT COUNT(*) FROM orders
        WHERE shipped_date IS NOT NULL AND shipped_date < order_date
    """)
    if shipped_before_ordered:
        issues.append({"issue": "shipped_date before order_date", "count": shipped_before_ordered})

    never_shipped = _scalar(conn, "SELECT COUNT(*) FROM orders WHERE shipped_date IS NULL")
    if never_shipped:
        issues.append({"issue": "orders with no shipped_date (never shipped / in transit)",
                        "count": never_shipped})

    required_before_ordered = _scalar(conn, """
        SELECT COUNT(*) FROM orders
        WHERE required_date IS NOT NULL AND required_date < order_date
    """)
    if required_before_ordered:
        issues.append({"issue": "required_date before order_date", "count": required_before_ordered})

    return issues


def check_suspicious_values(conn) -> list[dict[str, Any]]:
    issues = []
    neg_price = _scalar(conn, "SELECT COUNT(*) FROM order_details WHERE unit_price < 0")
    if neg_price:
        issues.append({"issue": "order_details.unit_price < 0", "count": neg_price})

    zero_or_neg_qty = _scalar(conn, "SELECT COUNT(*) FROM order_details WHERE quantity <= 0")
    if zero_or_neg_qty:
        issues.append({"issue": "order_details.quantity <= 0", "count": zero_or_neg_qty})

    bad_discount = _scalar(conn, "SELECT COUNT(*) FROM order_details WHERE discount < 0 OR discount > 1")
    if bad_discount:
        issues.append({"issue": "order_details.discount outside [0,1]", "count": bad_discount})

    neg_stock = _scalar(conn, "SELECT COUNT(*) FROM products WHERE units_in_stock < 0")
    if neg_stock:
        issues.append({"issue": "products.units_in_stock < 0", "count": neg_stock})

    return issues


def check_duplicates(conn) -> list[dict[str, Any]]:
    """Duplicate order-line rows (same order/product appearing more than
    once — would be silently double-counted by SUM aggregations)."""
    dup_lines = _scalar(conn, """
        SELECT COUNT(*) FROM (
            SELECT order_id, product_id, COUNT(*) c
            FROM order_details GROUP BY order_id, product_id HAVING COUNT(*) > 1
        ) t
    """)
    results = []
    if dup_lines:
        results.append({"table": "order_details", "issue": "duplicate (order_id, product_id) pairs",
                         "count": dup_lines})
    return results


def check_row_counts(conn) -> dict[str, int]:
    tables = ["customers", "orders", "order_details", "products", "categories",
              "employees", "suppliers", "shippers", "region", "territories"]
    return {t: _scalar(conn, f"SELECT COUNT(*) FROM {t}") for t in tables}


def build_report() -> dict[str, Any]:
    engine = get_app_engine()
    with engine.connect() as conn:
        nulls = check_null_counts(conn)
        orphans = check_orphaned_foreign_keys(conn)
        date_issues = check_invalid_dates(conn)
        value_issues = check_suspicious_values(conn)
        duplicates = check_duplicates(conn)
        row_counts = check_row_counts(conn)

    total_issues = len(nulls) + len(orphans) + len(date_issues) + len(value_issues) + len(duplicates)
    # Simple composite score: starts at 100, docked per issue found,
    # more for orphaned FKs / duplicates (structural) than for expected
    # nulls (e.g. shipped_date is legitimately null for unshipped orders).
    score = 100
    score -= len(orphans) * 15
    score -= len(duplicates) * 15
    score -= len(date_issues) * 5
    score -= len(value_issues) * 10
    score -= sum(1 for n in nulls if n["severity"] == "high") * 5
    score = max(0, score)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "row_counts": row_counts,
        "null_counts": nulls,
        "orphaned_foreign_keys": orphans,
        "date_issues": date_issues,
        "suspicious_values": value_issues,
        "duplicates": duplicates,
        "total_issues_found": total_issues,
        "quality_score": score,
        "summary": (
            f"{total_issues} data-quality item(s) flagged across "
            f"{sum(row_counts.values())} total rows. Composite quality score: {score}/100."
        ),
    }
    return report


def save_report() -> dict[str, Any]:
    report = build_report()
    DATA_QUALITY_REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(DATA_QUALITY_REPORT_PATH, "w") as f:
        json.dump(report, f, indent=2)
    log.info("Data quality report written to %s (score=%s)",
              DATA_QUALITY_REPORT_PATH, report["quality_score"])
    return report


if __name__ == "__main__":
    r = save_report()
    print(json.dumps(r, indent=2))
