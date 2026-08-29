"""DataPilot :: Explore Data — browse tables/views, schema, and previews (spec section 19)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import pandas as pd
import streamlit as st

from app.ui.theme import configure_page
from app.components.state import get_metadata_cached
from app.components.errors import friendly_errors
from database.queries.executor import run_readonly_query
from analytics.statistics.descriptive import describe_column

configure_page("Explore Data")
st.title("🔍 Explore Data")

with friendly_errors("loading the database schema"):
    metadata = get_metadata_cached()
objects = metadata["objects"]

table_name = st.selectbox("Table or view", sorted(objects.keys()))
obj = objects[table_name]

col1, col2, col3 = st.columns(3)
col1.metric("Type", obj["object_type"])
col2.metric("Rows", obj.get("row_count", "—"))
col3.metric("Columns", len(obj["columns"]))
st.caption(obj["description"])

st.subheader("Columns")
col_rows = [{"Column": c["name"], "Type": c["type"], "Nullable": c["nullable"]} for c in obj["columns"]]
st.dataframe(pd.DataFrame(col_rows), width="stretch", hide_index=True)

if obj.get("foreign_keys"):
    st.subheader("Foreign keys")
    fk_rows = [
        {"Column": fk["column"], "References": f"{fk['references_table']}.{fk['references_column']}"}
        for fk in obj["foreign_keys"]
    ]
    st.dataframe(pd.DataFrame(fk_rows), width="stretch", hide_index=True)

st.subheader("Preview")
n = st.slider("Rows to preview", 5, 100, 20)
# table_name comes only from the selectbox above (restricted to known
# schema objects), never from free text, so interpolating it here is safe.
preview = run_readonly_query(f"SELECT * FROM {table_name} LIMIT {n}")
if preview.success:
    st.dataframe(preview.dataframe, width="stretch", hide_index=True)
else:
    st.error(preview.error)

numeric_type_hints = ("int", "numeric", "double", "real", "decimal")
numeric_cols = [
    c["name"] for c in obj["columns"]
    if any(hint in c["type"].lower() for hint in numeric_type_hints)
]
if numeric_cols:
    st.subheader("Quick stats")
    stat_col = st.selectbox("Column", numeric_cols)
    full_result = run_readonly_query(f"SELECT {stat_col} FROM {table_name}", max_rows=100_000)
    if full_result.success and not full_result.dataframe.empty:
        stats = describe_column(full_result.dataframe, stat_col)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Mean", stats.mean)
        c2.metric("Median", stats.median)
        c3.metric("Min", stats.min)
        c4.metric("Max", stats.max)
