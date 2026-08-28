"""Tests for ai/schema/metadata_retrieval.py."""
from ai.schema.metadata_retrieval import retrieve_relevant_schema


def test_revenue_question_matches_revenue_category():
    r = retrieve_relevant_schema("What was our total revenue last quarter?")
    assert "revenue" in r.matched_categories
    assert "v_order_line_items" in r.tables or "v_monthly_revenue" in r.tables


def test_product_question_includes_products_table():
    r = retrieve_relevant_schema("Which products have the highest unit price?")
    assert "products" in r.matched_categories or "products" in r.tables


def test_region_question_matches_regions_category():
    r = retrieve_relevant_schema("Which region had the highest revenue growth?")
    assert "regions" in r.matched_categories


def test_trend_question_matches_trends_category():
    r = retrieve_relevant_schema("Show me the monthly revenue trend over time")
    assert "trends" in r.matched_categories
    assert "v_monthly_revenue" in r.tables


def test_customer_question_matches_customers_category():
    r = retrieve_relevant_schema("Which customers ordered the most?")
    assert "customers" in r.matched_categories


def test_vague_question_falls_back_to_fact_view():
    r = retrieve_relevant_schema("asdkfjalskdjf random gibberish text")
    assert "v_order_line_items" in r.tables


def test_max_tables_respected():
    r = retrieve_relevant_schema("revenue sales products customers region trend employee", max_tables=3)
    assert len(r.tables) <= 3


def test_to_prompt_text_includes_date_range():
    r = retrieve_relevant_schema("total revenue")
    text = r.to_prompt_text()
    assert "1996" in text and "1998" in text


def test_to_prompt_text_includes_column_names():
    r = retrieve_relevant_schema("total revenue by category")
    text = r.to_prompt_text()
    assert "revenue" in text
    assert "category_name" in text


def test_extra_categories_param_forces_inclusion():
    r = retrieve_relevant_schema("xyz", extra_categories=["inventory"])
    assert "inventory" in r.matched_categories
