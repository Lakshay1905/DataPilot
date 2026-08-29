"""DataPilot :: Streamlit page config and light theming shared by all pages."""
from __future__ import annotations

import streamlit as st

APP_ICON = "📊"


def configure_page(page_title: str | None = None) -> None:
    st.set_page_config(
        page_title=f"DataPilot – {page_title}" if page_title else "DataPilot",
        page_icon=APP_ICON,
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(
        """
        <style>
        .block-container { padding-top: 2rem; }
        [data-testid="stMetricValue"] { font-size: 1.5rem; }
        </style>
        """,
        unsafe_allow_html=True,
    )
