"""DataPilot :: Ask Data — the main conversational interface (spec section 2, 15)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import streamlit as st

from app.ui.theme import configure_page
from app.components.state import get_llm, get_context, get_chat_log, add_to_history
from app.components.result_display import render_full_response
from ai.llm_client import NullLLMClient
from analytics.analysis_engine import analyze_question

configure_page("Ask Data")
st.title("💬 Ask Data")
st.caption(
    "Ask a business question in plain English. Answers are grounded in real "
    "query results — the AI never invents numbers. Ask follow-ups naturally."
)

llm = get_llm()
if isinstance(llm, NullLLMClient):
    st.warning(
        "No LLM provider is configured. Set ANTHROPIC_API_KEY, GEMINI_API_KEY, "
        "or OPENAI_API_KEY (matching LLM_PROVIDER) in your .env file, then restart the app.",
        icon="⚠️",
    )

chat_log = get_chat_log()

for i, turn in enumerate(chat_log):
    with st.chat_message(turn["role"]):
        if turn["role"] == "user":
            st.markdown(turn["content"])
        else:
            resp = turn["response"]
            if resp.success and resp.insights and resp.insights.bullets:
                st.markdown(resp.insights.bullets[0])
            elif not resp.success:
                st.error(resp.error or "Something went wrong.")
            render_full_response(resp, key_prefix=f"hist{i}")


def _handle_question(question: str) -> None:
    chat_log.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.spinner("Analyzing..."):
            ctx = get_context()
            resp = analyze_question(question, llm, context=ctx)
        if resp.success and resp.insights and resp.insights.bullets:
            st.markdown(resp.insights.bullets[0])
        elif not resp.success:
            st.error(resp.error or "Something went wrong.")
        render_full_response(resp, key_prefix=f"live{len(chat_log)}")
    chat_log.append({"role": "assistant", "content": "", "response": resp})
    add_to_history(question, resp)


pending = st.session_state.pop("pending_question", None)
if pending:
    _handle_question(pending)

user_input = st.chat_input("Ask a question about your data...")
if user_input:
    _handle_question(user_input)

if not chat_log and not pending:
    st.info(
        'Try: "What were the top 5 products by revenue?" or '
        '"Show me the monthly revenue trend"'
    )
