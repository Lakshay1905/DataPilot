"""
DataPilot :: Data-quality-aware caveats (spec section 14).

Cross-references the Phase 1 data-quality report
(data/processed/data_quality_report.json) against the SQL/columns
actually used in an analysis. If a question touches a column with a
known, material data-quality issue (e.g. grouping by region when 61% of
orders have no ship_region on file), a caveat is generated automatically
— e.g. "This analysis excludes/may be skewed by rows where ship_region
is missing (61% of orders)."

Also checks for one dynamic issue that can't be precomputed statically:
whether the most recent period in a trend result is a PARTIAL period
(the underlying data's date range ends mid-month/mid-quarter), which
would make a naive period-over-period comparison misleading.
"""
from __future__ import annotations

import calendar
import json
from datetime import date

from config.settings import DATA_QUALITY_REPORT_PATH, METADATA_PATH
from config.logging_config import get_logger

log = get_logger(__name__)


def _load_report() -> dict | None:
    if not DATA_QUALITY_REPORT_PATH.exists():
        log.warning("No cached data quality report at %s — run pipelines.data_quality_checks first",
                     DATA_QUALITY_REPORT_PATH)
        return None
    with open(DATA_QUALITY_REPORT_PATH) as f:
        return json.load(f)


def null_column_caveats(sql: str, df_columns: list[str]) -> list[str]:
    """Returns caveats for any null_counts entry whose column is
    referenced by the query (by name, in SQL text or result columns)."""
    report = _load_report()
    if not report:
        return []

    haystack = (sql or "").lower() + " " + " ".join(c.lower() for c in df_columns)
    caveats = []
    for entry in report.get("null_counts", []):
        col = entry["column"]
        if col.lower() in haystack and entry["severity"] in ("high", "medium"):
            caveats.append(
                f"{entry['table']}.{col} is missing for {entry['null_pct']}% of rows "
                f"({entry['null_count']} of {entry['total_rows']}) — results grouped or "
                f"filtered by this field may under-represent affected rows."
            )
    return caveats


def incomplete_final_period_caveat(period_labels: list[str]) -> str | None:
    """If the last period in a monthly trend looks like a calendar month
    but the underlying dataset's max order date falls before that
    month's last day, the final period is partial and any
    period-over-period comparison involving it is misleading."""
    if not period_labels:
        return None
    if not METADATA_PATH.exists():
        return None
    with open(METADATA_PATH) as f:
        metadata = json.load(f)
    max_date_str = metadata.get("date_range", {}).get("max_order_date")
    if not max_date_str:
        return None

    try:
        max_date = date.fromisoformat(max_date_str)
    except ValueError:
        return None

    last_label = period_labels[-1]
    try:
        last_period = date.fromisoformat(str(last_label)[:10])
    except ValueError:
        return None

    if last_period.year == max_date.year and last_period.month == max_date.month:
        last_day_of_month = calendar.monthrange(max_date.year, max_date.month)[1]
        if max_date.day < last_day_of_month:
            return (
                f"The most recent period ({last_label}) is INCOMPLETE — the underlying data "
                f"only extends through {max_date_str}, not the full month. Any comparison "
                f"involving this period will understate it relative to complete periods."
            )
    return None
