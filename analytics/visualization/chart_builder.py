"""
DataPilot :: Chart building (spec section 20 - Plotly).

Turns a ChartSpec (analytics/visualization/chart_selector.py) + the
DataFrame it was selected for into an actual Plotly figure object.
Phase 4's Streamlit app will call st.plotly_chart(fig) directly on what
this returns.

chart_type == "metric" and "table" don't produce a Plotly figure (a KPI
card and a data table are rendered as native Streamlit widgets in Phase 4,
not as charts) — build_figure returns None for those; callers check
chart_type first.
"""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from analytics.visualization.chart_selector import ChartSpec

_TEMPLATE = "plotly_white"


def build_figure(df: pd.DataFrame, spec: ChartSpec) -> go.Figure | None:
    if spec.chart_type == "line":
        fig = px.line(df, x=spec.x, y=spec.y, color=spec.color, title=spec.title, markers=True)
    elif spec.chart_type == "bar":
        fig = px.bar(df, x=spec.x, y=spec.y, title=spec.title)
    elif spec.chart_type == "horizontal_bar":
        sorted_df = df.sort_values(spec.y, ascending=True)
        fig = px.bar(sorted_df, x=spec.y, y=spec.x, orientation="h", title=spec.title)
    elif spec.chart_type == "histogram":
        fig = px.histogram(df, x=spec.x, title=spec.title)
    elif spec.chart_type == "scatter":
        fig = px.scatter(df, x=spec.x, y=spec.y, title=spec.title)
    elif spec.chart_type in ("metric", "table"):
        return None
    else:
        return None

    fig.update_layout(template=_TEMPLATE, margin=dict(l=40, r=20, t=50, b=40))
    return fig