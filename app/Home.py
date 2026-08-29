"""DataPilot :: Overview page (Streamlit entrypoint).

Run with: streamlit run app/Home.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import streamlit as st

from app.ui.theme import configure_page
from app.components.state import get_history, get_metadata_cached
from app.components.errors import friendly_errors
from database.connection.engine import check_connectivity

configure_page("Overview")

st.title("📊 DataPilot")
st.caption(
    "AI-powered natural language data analysis — ask a business question, "
    "get a validated, grounded answer with a chart and explained insights."
)

with friendly_errors("checking the database connection"):
    status = check_connectivity()

with friendly_errors("loading the database schema"):
    metadata = get_metadata_cached()

col1, col2, col3 = st.columns(3)
with col1:
    db_ok = status["app"] and status["readonly"]
    st.metric("Database", "Connected" if db_ok else "Disconnected")
with col2:
    st.metric("Tables & Views", len(metadata["objects"]))
with col3:
    date_range = metadata["date_range"]
    st.metric("Order Date Range", f"{date_range['min_order_date']} → {date_range['max_order_date']}")

if not (status["app"] and status["readonly"]):
    st.error(f"Database connectivity issue: {status['error']}")

st.divider()

left, right = st.columns([2, 1])

with left:
    st.subheader("Quick-start questions")
    st.caption("Click one to jump straight into Ask Data.")
    quick_questions = [
        "What were the top 5 products by revenue?",
        "Which category had the highest revenue?",
        "Show me the monthly revenue trend",
        "What is the average order value?",
        "Which regions had the highest revenue?",
    ]
    for q in quick_questions:
        if st.button(q, width="stretch", key=f"quick_{q}"):
            st.session_state["pending_question"] = q
            st.switch_page("pages/1_💬_Ask_Data.py")

with right:
    st.subheader("Recent analyses")
    history = get_history()
    if not history:
        st.caption("No analyses yet — ask a question to get started.")
    else:
        for entry in reversed(history[-5:]):
            icon = "✅" if entry["response"].success else "❌"
            st.markdown(f"{icon} {entry['question']}")

st.divider()
st.subheader("Available tables & views")
rows = [
    {
        "Name": name,
        "Type": obj["object_type"],
        "Rows": obj.get("row_count"),
        "Description": obj["description"],
    }
    for name, obj in metadata["objects"].items()
]
st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
