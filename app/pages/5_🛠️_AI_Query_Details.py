"""DataPilot :: AI / Query Details — full transparency (spec section 17)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import streamlit as st

from app.ui.theme import configure_page
from app.components.state import get_history
from app.components.result_display import render_transparency_body

configure_page("AI / Query Details")
st.title("🛠️ AI / Query Details")
st.caption(
    "Full transparency into how an answer was produced: schema retrieval, "
    "SQL generation attempts, validation, and execution."
)

history = get_history()
if not history:
    st.info("No analyses yet. Ask something on the Ask Data page first.")
    st.stop()

options = [f"{i}: {entry['question']}" for i, entry in enumerate(history)]
selected = st.selectbox("Select an analysis", options[::-1])
idx = int(selected.split(":")[0])
entry = history[idx]
resp = entry["response"]

st.subheader(entry["question"])
c1, c2 = st.columns(2)
c1.metric("Success", "Yes" if resp.success else "No")
c2.metric("Duration", f"{resp.duration_ms}ms")

intent = resp.query_response.intent if resp.query_response else None
if intent:
    st.markdown("**Extracted intent**")
    st.json({
        "categories": intent.categories,
        "metrics": intent.metrics,
        "dimensions": intent.dimensions,
        "time_period": intent.time_period,
        "wants_ranking": intent.wants_ranking,
        "top_n": intent.top_n,
        "wants_comparison": intent.wants_comparison,
        "wants_trend": intent.wants_trend,
        "is_follow_up": intent.is_follow_up,
        "requires_multi_step": intent.requires_multi_step,
    })
elif resp.is_multi_step:
    st.caption("Multi-step analysis — each sub-question has its own extracted intent, shown below.")

st.divider()
render_transparency_body(resp, key_prefix=f"aidetail{idx}")

if resp.insights and resp.insights.facts_used:
    st.divider()
    st.markdown("**Facts sent to the insight-generation LLM** (it may only narrate these numbers):")
    for fact in resp.insights.facts_used:
        st.code(fact, language=None)
