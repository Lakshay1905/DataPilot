"""
DataPilot :: Schema metadata extraction.

Produces a single JSON artifact (data/processed/schema_metadata.json)
combining:
  1. Structural facts introspected straight from PostgreSQL (tables,
     views, columns, types, nullability, primary keys, foreign keys).
  2. The hand-curated business layer (ai/schema/business_metadata.py):
     plain-English descriptions, which columns are metrics vs dimensions,
     and which tables answer which question categories.

This file is what Phase 2's metadata-retrieval step reads and filters
down before ever calling the SQL-generation LLM — the model never sees
a raw `information_schema` dump.

Run directly: `python -m ai.schema.metadata_extractor`
"""
from __future__ import annotations

import json
from datetime import datetime, date, timezone
from typing import Any

from sqlalchemy import inspect, text

from config.settings import METADATA_PATH
from config.logging_config import get_logger
from database.connection.engine import get_app_engine
from ai.schema.business_metadata import (
    TABLE_DESCRIPTIONS,
    METRICS,
    DIMENSIONS,
    QUESTION_CATEGORY_TABLES,
)

log = get_logger(__name__)

# Tables that exist in the raw Northwind dump but add no analytical value
# for DataPilot's use case (demographics tables ship empty in this dataset,
# us_states is a static geography lookup unrelated to sales). Excluding
# them keeps the metadata the LLM sees focused and reduces token usage.
EXCLUDED_OBJECTS = {"customer_demographics", "customer_customer_demo", "us_states"}


def _extract_tables_and_views(engine) -> dict[str, dict[str, Any]]:
    inspector = inspect(engine)
    objects: dict[str, dict[str, Any]] = {}

    all_tables = set(inspector.get_table_names()) - EXCLUDED_OBJECTS
    all_views = set(inspector.get_view_names()) - EXCLUDED_OBJECTS

    for name in sorted(all_tables | all_views):
        is_view = name in all_views
        columns = []
        for col in inspector.get_columns(name):
            columns.append({
                "name": col["name"],
                "type": str(col["type"]),
                "nullable": col["nullable"],
            })

        pk_cols: list[str] = []
        fks: list[dict[str, str]] = []
        if not is_view:
            pk = inspector.get_pk_constraint(name)
            pk_cols = pk.get("constrained_columns") or []
            for fk in inspector.get_foreign_keys(name):
                fks.append({
                    "column": fk["constrained_columns"][0],
                    "references_table": fk["referred_table"],
                    "references_column": fk["referred_columns"][0],
                })

        objects[name] = {
            "object_type": "view" if is_view else "table",
            "description": TABLE_DESCRIPTIONS.get(name, ""),
            "columns": columns,
            "primary_key": pk_cols,
            "foreign_keys": fks,
            "dimensions": DIMENSIONS.get(name, []),
        }
    return objects


def _row_counts(engine, table_names: list[str]) -> dict[str, int]:
    counts = {}
    with engine.connect() as conn:
        for t in table_names:
            try:
                counts[t] = conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one()
            except Exception as exc:  # noqa: BLE001
                log.warning("Could not count rows for %s: %s", t, exc)
                counts[t] = None
    return counts


def _date_range(engine) -> dict[str, str]:
    with engine.connect() as conn:
        row = conn.execute(text("SELECT MIN(order_date), MAX(order_date) FROM orders")).one()
    return {"min_order_date": str(row[0]), "max_order_date": str(row[1])}


def build_metadata() -> dict[str, Any]:
    engine = get_app_engine()
    objects = _extract_tables_and_views(engine)
    counts = _row_counts(engine, list(objects.keys()))
    for name, count in counts.items():
        objects[name]["row_count"] = count

    metadata = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "database": "datapilot (Northwind schema)",
        "dataset_source": "https://github.com/pthom/northwind_psql",
        "date_range": _date_range(engine),
        "objects": objects,
        "metrics": METRICS,
        "question_category_tables": QUESTION_CATEGORY_TABLES,
        "default_revenue_metric": "v_order_line_items.revenue",
        "notes": (
            "Prefer v_order_line_items / v_order_summary / v_monthly_revenue "
            "over manually joining base tables — they are pre-joined and "
            "pre-aggregated for the common analytical grains."
        ),
    }
    return metadata


class _DateEncoder(json.JSONEncoder):
    def default(self, o):  # noqa: ANN001
        if isinstance(o, (datetime, date)):
            return str(o)
        return super().default(o)


def save_metadata(metadata: dict[str, Any] | None = None) -> None:
    metadata = metadata or build_metadata()
    METADATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(METADATA_PATH, "w") as f:
        json.dump(metadata, f, indent=2, cls=_DateEncoder)
    log.info("Wrote schema metadata for %d objects to %s", len(metadata["objects"]), METADATA_PATH)


def load_metadata() -> dict[str, Any]:
    if not METADATA_PATH.exists():
        log.info("No cached metadata found, extracting now")
        save_metadata()
    with open(METADATA_PATH) as f:
        return json.load(f)


if __name__ == "__main__":
    save_metadata()
    print(f"Metadata written to {METADATA_PATH}")
