"""DataPilot :: Data Quality — the Phase 1 report, refreshable (spec section 19)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import pandas as pd
import streamlit as st

from app.ui.theme import configure_page
from app.components.errors import friendly_errors
from config.settings import DATA_QUALITY_REPORT_PATH
from pipelines.data_quality_checks import save_report

configure_page("Data Quality")
st.title("✅ Data Quality")

if st.button("🔄 Recompute report"):
    with st.spinner("Running data quality checks..."):
        with friendly_errors("recomputing the data quality report"):
            save_report()
    st.rerun()

if not DATA_QUALITY_REPORT_PATH.exists():
    with st.spinner("No cached report found — computing now..."):
        with friendly_errors("computing the data quality report"):
            save_report()

with open(DATA_QUALITY_REPORT_PATH) as f:
    report = json.load(f)

col1, col2, col3 = st.columns(3)
col1.metric("Quality score", f"{report['quality_score']}/100")
col2.metric("Issues flagged", report["total_issues_found"])
col3.metric("Generated", report["generated_at"][:19].replace("T", " "))

st.caption(report["summary"])
st.divider()

st.subheader("Row counts")
st.dataframe(
    pd.DataFrame(list(report["row_counts"].items()), columns=["Table", "Rows"]),
    width="stretch", hide_index=True,
)

st.subheader("Null values in business-critical columns")
if report["null_counts"]:
    st.dataframe(pd.DataFrame(report["null_counts"]), width="stretch", hide_index=True)
else:
    st.success("No material null-value issues detected.")

st.subheader("Orphaned foreign keys")
if report["orphaned_foreign_keys"]:
    st.dataframe(pd.DataFrame(report["orphaned_foreign_keys"]), width="stretch", hide_index=True)
else:
    st.success("No orphaned foreign keys — referential integrity is intact.")

st.subheader("Duplicate records")
if report["duplicates"]:
    st.dataframe(pd.DataFrame(report["duplicates"]), width="stretch", hide_index=True)
else:
    st.success("No duplicate order lines detected.")

st.subheader("Date issues")
if report["date_issues"]:
    st.dataframe(pd.DataFrame(report["date_issues"]), width="stretch", hide_index=True)
else:
    st.success("No date anomalies detected.")

st.subheader("Suspicious values")
if report["suspicious_values"]:
    st.dataframe(pd.DataFrame(report["suspicious_values"]), width="stretch", hide_index=True)
else:
    st.success("No suspicious numeric values detected.")
