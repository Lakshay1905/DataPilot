"""Tests for ai/schema/metadata_extractor.py."""
from ai.schema.metadata_extractor import build_metadata, EXCLUDED_OBJECTS


def test_build_metadata_includes_core_tables_and_views():
    meta = build_metadata()
    objects = meta["objects"]
    for expected in ["orders", "order_details", "products", "customers",
                      "categories", "v_order_line_items", "v_order_summary",
                      "v_monthly_revenue"]:
        assert expected in objects, f"missing {expected}"


def test_excluded_objects_are_not_present():
    meta = build_metadata()
    for excluded in EXCLUDED_OBJECTS:
        assert excluded not in meta["objects"]


def test_every_object_has_a_description():
    meta = build_metadata()
    missing_desc = [name for name, obj in meta["objects"].items() if not obj["description"]]
    assert missing_desc == [], f"objects missing business descriptions: {missing_desc}"


def test_fact_view_has_expected_columns():
    meta = build_metadata()
    cols = {c["name"] for c in meta["objects"]["v_order_line_items"]["columns"]}
    for expected_col in ["revenue", "category_name", "customer_country", "order_year"]:
        assert expected_col in cols


def test_foreign_keys_captured_for_base_tables():
    meta = build_metadata()
    order_details_fks = meta["objects"]["order_details"]["foreign_keys"]
    referenced_tables = {fk["references_table"] for fk in order_details_fks}
    assert referenced_tables == {"orders", "products"}


def test_row_counts_are_populated_and_nonzero_for_core_tables():
    meta = build_metadata()
    assert meta["objects"]["orders"]["row_count"] == 830
    assert meta["objects"]["order_details"]["row_count"] == 2155


def test_date_range_reflects_actual_data():
    meta = build_metadata()
    assert meta["date_range"]["min_order_date"] == "1996-07-04"
    assert meta["date_range"]["max_order_date"] == "1998-05-06"


def test_question_category_tables_reference_real_objects():
    meta = build_metadata()
    all_objects = set(meta["objects"].keys())
    for category, tables in meta["question_category_tables"].items():
        for t in tables:
            assert t in all_objects, f"{category} references unknown object {t}"
