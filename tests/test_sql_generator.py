"""Tests for ai/sql/sql_generator.py."""
from ai.sql.sql_generator import generate_sql, correct_sql
from ai.schema.metadata_retrieval import retrieve_relevant_schema
from tests.fakes import FakeLLMClient


def test_generate_sql_strips_markdown_fences():
    llm = FakeLLMClient(["```sql\nSELECT * FROM v_order_line_items LIMIT 5\n```"])
    schema = retrieve_relevant_schema("total revenue")
    result = generate_sql("total revenue", schema, llm)
    assert result.sql == "SELECT * FROM v_order_line_items LIMIT 5"
    assert not result.sql.startswith("```")


def test_generate_sql_passes_through_clean_sql():
    llm = FakeLLMClient(["SELECT category_name, SUM(revenue) FROM v_order_line_items GROUP BY category_name"])
    schema = retrieve_relevant_schema("revenue by category")
    result = generate_sql("revenue by category", schema, llm)
    assert result.sql.startswith("SELECT")
    assert result.is_correction is False
    assert result.attempt == 1


def test_generate_sql_includes_schema_in_prompt():
    llm = FakeLLMClient(["SELECT 1"])
    schema = retrieve_relevant_schema("total revenue")
    generate_sql("total revenue", schema, llm)
    _, user_message = llm.call_log[0]
    assert "v_order_line_items" in user_message
    assert "total revenue" in user_message.lower() or "total revenue" in user_message


def test_generate_sql_includes_ranking_hint_from_intent():
    from ai.planner.query_understanding import QueryIntent
    llm = FakeLLMClient(["SELECT 1"])
    schema = retrieve_relevant_schema("top products")
    intent = QueryIntent(raw_question="top 5 products", wants_ranking=True, top_n=5)
    generate_sql("top 5 products by revenue", schema, llm, intent=intent)
    _, user_message = llm.call_log[0]
    assert "ranking" in user_message.lower() or "N=5" in user_message


def test_correct_sql_includes_error_and_failed_query():
    llm = FakeLLMClient(["SELECT * FROM v_order_line_items LIMIT 5"])
    schema = retrieve_relevant_schema("total revenue")
    result = correct_sql("total revenue", schema, "SELECT * FROM nonexistent",
                          "table 'nonexistent' does not exist", llm, attempt=2)
    assert result.is_correction is True
    assert result.attempt == 2
    _, user_message = llm.call_log[0]
    assert "nonexistent" in user_message
    assert "does not exist" in user_message
