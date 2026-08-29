"""
Tests for the Streamlit app (Phase 4), using streamlit.testing.v1.AppTest.

These actually RUN each page's script (not just import it), catching real
runtime errors that a plain import check would miss — wrong widget kwargs,
broken session_state access, bad DataFrame column references, etc.

LLM-dependent pages get a FakeLLMClient pre-seeded into session_state
BEFORE at.run() — app/components/state.py::get_llm() only creates a real
client if one isn't already present, so this cleanly substitutes for a
real API key with no test-only code paths in the app itself.
"""
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from tests.fakes import FakeLLMClient
from analytics.analysis_engine import analyze_question

APP_DIR = Path(__file__).resolve().parent.parent / "app"

_INTENT_JSON = json.dumps({
    "categories": ["products"], "metrics": ["revenue"], "dimensions": ["product"],
    "time_period": None, "wants_ranking": True, "top_n": 5,
    "wants_comparison": False, "wants_trend": False, "is_follow_up": False,
    "requires_multi_step": False,
})
_RANKING_SQL = (
    "SELECT product_name, SUM(revenue) AS total_revenue FROM v_order_line_items "
    "GROUP BY product_name ORDER BY total_revenue DESC LIMIT 5"
)
_INSIGHT_TEXT = "- Cote de Blaye generated the highest revenue among all products."


def _seeded_history_entry():
    """Builds one real AnalysisResponse (against the real DB) for pages
    that need pre-existing history (Query History, AI Query Details)."""
    llm = FakeLLMClient([_INTENT_JSON, _RANKING_SQL, _INSIGHT_TEXT])
    resp = analyze_question("What were the top 5 products by revenue?", llm)
    assert resp.success, f"seed analysis failed: {resp.error}"
    return {"timestamp": "2026-01-01 00:00:00", "question": "What were the top 5 products by revenue?",
            "response": resp}


# --- Home ---

def test_home_page_renders_without_exception():
    at = AppTest.from_file(f"{APP_DIR}/Home.py")
    at.run(timeout=30)
    assert not at.exception


def test_home_page_shows_db_and_metadata_metrics():
    at = AppTest.from_file(f"{APP_DIR}/Home.py")
    at.run(timeout=30)
    labels = [m.label for m in at.metric]
    assert "Database" in labels
    assert "Tables & Views" in labels
    assert "Order Date Range" in labels


def test_home_page_lists_quick_start_question_buttons():
    at = AppTest.from_file(f"{APP_DIR}/Home.py")
    at.run(timeout=30)
    assert len(at.button) >= 5


# --- Ask Data ---

def test_ask_data_page_renders_without_exception():
    at = AppTest.from_file(f"{APP_DIR}/pages/1_💬_Ask_Data.py")
    at.session_state["llm"] = FakeLLMClient()
    at.run(timeout=30)
    assert not at.exception


def test_ask_data_page_warns_when_no_llm_configured():
    from ai.llm_client import NullLLMClient
    at = AppTest.from_file(f"{APP_DIR}/pages/1_💬_Ask_Data.py")
    at.session_state["llm"] = NullLLMClient()
    at.run(timeout=30)
    assert not at.exception
    assert any("No LLM provider is configured" in w.value for w in at.warning)


def test_ask_data_page_handles_a_question_end_to_end():
    at = AppTest.from_file(f"{APP_DIR}/pages/1_💬_Ask_Data.py")
    at.session_state["llm"] = FakeLLMClient([_INTENT_JSON, _RANKING_SQL, _INSIGHT_TEXT])
    at.run(timeout=30)
    at.chat_input[0].set_value("What were the top 5 products by revenue?").run(timeout=30)
    assert not at.exception
    all_text = " ".join(m.value for m in at.markdown)
    assert "Cote de Blaye" in all_text


def test_ask_data_page_handles_pending_question_from_home_page():
    at = AppTest.from_file(f"{APP_DIR}/pages/1_💬_Ask_Data.py")
    at.session_state["llm"] = FakeLLMClient([_INTENT_JSON, _RANKING_SQL, _INSIGHT_TEXT])
    at.session_state["pending_question"] = "What were the top 5 products by revenue?"
    at.run(timeout=30)
    assert not at.exception
    all_text = " ".join(m.value for m in at.markdown)
    assert "Cote de Blaye" in all_text


def test_ask_data_page_shows_error_on_query_failure():
    llm = FakeLLMClient([
        _INTENT_JSON,
        "SELECT * FROM totally_made_up_table_one",
        "SELECT * FROM totally_made_up_table_two",
        "SELECT * FROM totally_made_up_table_three",
    ])
    at = AppTest.from_file(f"{APP_DIR}/pages/1_💬_Ask_Data.py")
    at.session_state["llm"] = llm
    at.run(timeout=30)
    at.chat_input[0].set_value("impossible question").run(timeout=30)
    assert not at.exception
    assert len(at.error) > 0


# --- Explore Data ---

def test_explore_data_page_renders_without_exception():
    at = AppTest.from_file(f"{APP_DIR}/pages/2_🔍_Explore_Data.py")
    at.run(timeout=30)
    assert not at.exception


def test_explore_data_page_shows_table_metrics():
    at = AppTest.from_file(f"{APP_DIR}/pages/2_🔍_Explore_Data.py")
    at.run(timeout=30)
    labels = [m.label for m in at.metric]
    assert "Type" in labels
    assert "Rows" in labels
    assert "Columns" in labels


def test_explore_data_page_switching_table_selection_works():
    at = AppTest.from_file(f"{APP_DIR}/pages/2_🔍_Explore_Data.py")
    at.run(timeout=30)
    select = at.selectbox[0]
    other_option = next(o for o in select.options if o != select.value)
    select.set_value(other_option).run(timeout=30)
    assert not at.exception


# --- Query History ---

def test_query_history_page_shows_empty_state():
    at = AppTest.from_file(f"{APP_DIR}/pages/3_🕘_Query_History.py")
    at.run(timeout=30)
    assert not at.exception
    assert any("No analyses yet" in i.value for i in at.info)


def test_query_history_page_shows_seeded_entry():
    at = AppTest.from_file(f"{APP_DIR}/pages/3_🕘_Query_History.py")
    at.session_state["analysis_history"] = [_seeded_history_entry()]
    at.run(timeout=30)
    assert not at.exception
    assert len(at.dataframe) >= 1


def test_query_history_page_rerun_button_works():
    at = AppTest.from_file(f"{APP_DIR}/pages/3_🕘_Query_History.py")
    at.session_state["analysis_history"] = [_seeded_history_entry()]
    at.session_state["llm"] = FakeLLMClient([_INTENT_JSON, _RANKING_SQL, _INSIGHT_TEXT])
    at.run(timeout=30)
    at.button[0].click().run(timeout=30)
    assert not at.exception


# --- Data Quality ---

def test_data_quality_page_renders_without_exception():
    at = AppTest.from_file(f"{APP_DIR}/pages/4_✅_Data_Quality.py")
    at.run(timeout=30)
    assert not at.exception


def test_data_quality_page_shows_score_metric():
    at = AppTest.from_file(f"{APP_DIR}/pages/4_✅_Data_Quality.py")
    at.run(timeout=30)
    labels = [m.label for m in at.metric]
    assert "Quality score" in labels


# --- AI / Query Details ---

def test_ai_query_details_page_shows_empty_state():
    at = AppTest.from_file(f"{APP_DIR}/pages/5_🛠️_AI_Query_Details.py")
    at.run(timeout=30)
    assert not at.exception
    assert any("No analyses yet" in i.value for i in at.info)


def test_ai_query_details_page_shows_intent_for_seeded_entry():
    at = AppTest.from_file(f"{APP_DIR}/pages/5_🛠️_AI_Query_Details.py")
    at.session_state["analysis_history"] = [_seeded_history_entry()]
    at.run(timeout=30)
    assert not at.exception
    assert len(at.json) >= 1
    assert any(sql.value and "v_order_line_items" in sql.value for sql in at.code if sql.value)


def test_ai_query_details_page_handles_multi_step_entry():
    intent_json = json.dumps({
        "categories": ["regions", "products"], "metrics": ["revenue"], "dimensions": [],
        "time_period": None, "wants_ranking": False, "top_n": None,
        "wants_comparison": True, "wants_trend": False, "is_follow_up": False,
        "requires_multi_step": True,
    })
    sub_intent = json.dumps({
        "categories": ["revenue"], "metrics": ["revenue"], "dimensions": ["category"],
        "time_period": None, "wants_ranking": False, "top_n": None,
        "wants_comparison": False, "wants_trend": False, "is_follow_up": False,
        "requires_multi_step": False,
    })
    llm = FakeLLMClient([
        intent_json,
        json.dumps({"sub_questions": ["What is total revenue by category?"]}),
        sub_intent,
        "SELECT category_name, SUM(revenue) AS total_revenue FROM v_order_line_items GROUP BY category_name",
        "- Category revenue is concentrated in a few leaders.",
    ])
    resp = analyze_question("Break down revenue in detail", llm)
    assert resp.success and resp.is_multi_step

    at = AppTest.from_file(f"{APP_DIR}/pages/5_🛠️_AI_Query_Details.py")
    at.session_state["analysis_history"] = [
        {"timestamp": "2026-01-01 00:00:00", "question": "Break down revenue in detail", "response": resp}
    ]
    at.run(timeout=30)
    assert not at.exception
