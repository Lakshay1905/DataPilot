"""
DataPilot :: Streamlit session state helpers.

Streamlit reruns the whole script top-to-bottom on every interaction, so
anything that shouldn't be recreated each time (the LLM client, the
conversational context, the analysis history) must live in
st.session_state. This module is the single place that owns those keys
so every page reads/writes them the same way.

Testing note: tests can pre-seed st.session_state["llm"] with a
FakeLLMClient before running a page via AppTest — get_llm() only creates
a real client if one isn't already present, so injection works cleanly.
"""
from __future__ import annotations

import datetime

import streamlit as st

from ai.llm_client import get_llm_client, LLMClient
from ai.planner.conversation_context import ConversationContext


def get_llm() -> LLMClient:
    if "llm" not in st.session_state:
        st.session_state.llm = get_llm_client()
    return st.session_state.llm


def get_context() -> ConversationContext:
    if "conversation_context" not in st.session_state:
        st.session_state.conversation_context = ConversationContext(max_turns=8)
    return st.session_state.conversation_context


def get_chat_log() -> list[dict]:
    """Ask Data page's chat bubble history (role/content/response per turn)."""
    if "chat_log" not in st.session_state:
        st.session_state.chat_log = []
    return st.session_state.chat_log


def get_history() -> list[dict]:
    """Full analysis history across the whole app — used by Query History
    and AI / Query Details pages."""
    if "analysis_history" not in st.session_state:
        st.session_state.analysis_history = []
    return st.session_state.analysis_history


def add_to_history(question: str, response) -> None:
    get_history().append({
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "question": question,
        "response": response,
    })
