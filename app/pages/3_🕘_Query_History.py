"""DataPilot :: Query History — revisit, inspect, and rerun past analyses (spec section 16)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import pandas as pd
import streamlit as st

from app.ui.theme import configure_page
from app.components.state import get_history, get_llm, get_context, add_to_history
from app.components.result_display import render_full_response
from analytics.analysis_engine import analyze_question

configure_page("Query History")
st.title("🕘 Query History")

history = get_history()
if not history:
    st.info("No analyses yet. Ask something on the Ask Data page first.")
    st.stop()

rows = []
for i, entry in enumerate(history):
    resp = entry["response"]
    rows.append({
        "#": i,
        "Time": entry["timestamp"],
        "Question": entry["question"],
        "Status": "✅" if resp.success else "❌",
        "Chart": resp.chart_spec.chart_type if resp.chart_spec else "—",
        "Rows": resp.query_response.row_count if resp.query_response else "—",
    })
st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

st.divider()

options = [f"{i}: {entry['question']}" for i, entry in enumerate(history)]
selected = st.selectbox("Inspect an analysis", options[::-1])
idx = int(selected.split(":")[0])
entry = history[idx]

st.subheader(entry["question"])
st.caption(entry["timestamp"])
render_full_response(entry["response"], key_prefix=f"histdetail{idx}")

if st.button("🔁 Rerun this question"):
    with st.spinner("Re-running..."):
        llm = get_llm()
        ctx = get_context()
        resp = analyze_question(entry["question"], llm, context=ctx)
    add_to_history(entry["question"], resp)
    st.rerun()
