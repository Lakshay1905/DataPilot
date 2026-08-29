"""
DataPilot :: Shared rendering for an AnalysisResponse (spec section 17 —
transparency: Question -> Relevant Tables -> Generated SQL -> Query Result
-> Analysis -> Visualization -> Final Insight, as an expandable section).

Used identically by the Ask Data page (rendering a live result) and the
Query History / AI Query Details pages (replaying a past result from
session state) so the "how was this answered" view never diverges.
"""
from __future__ import annotations

import streamlit as st

from analytics.analysis_engine import AnalysisResponse
from analytics.visualization.chart_builder import build_figure
from ai.query_engine import QueryEngineResponse


def _format_metric(value) -> str:
    try:
        return f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return str(value)


def render_chart(resp: AnalysisResponse) -> None:
    if not resp.success or resp.chart_spec is None:
        return
    spec = resp.chart_spec
    df = resp.dataframe

    if spec.chart_type == "metric":
        st.metric(label=spec.title or "Result", value=_format_metric(spec.metric_value))
    elif spec.chart_type == "table" or df.empty:
        if not df.empty:
            st.dataframe(df, width="stretch", hide_index=True)
    else:
        fig = build_figure(df, spec)
        if fig is not None:
            st.plotly_chart(fig, width="stretch")
        else:
            st.dataframe(df, width="stretch", hide_index=True)


def render_insights(resp: AnalysisResponse) -> None:
    if resp.insights and resp.insights.bullets:
        for bullet in resp.insights.bullets:
            st.markdown(f"- {bullet}")


def render_data_quality_notes(resp: AnalysisResponse) -> None:
    for note in resp.data_quality_notes:
        st.warning(note, icon="⚠️")


def _render_attempts(qr: QueryEngineResponse, key_prefix: str = "") -> None:
    if len(qr.attempts) <= 1 and (not qr.attempts or qr.attempts[0].succeeded):
        return
    st.markdown("**SQL generation attempts:**")
    for a in qr.attempts:
        status = "✅" if a.succeeded else "❌"
        label = f"{status} Attempt {a.attempt_number}" + (" (correction)" if a.is_correction else "")
        with st.expander(label, expanded=False, key=f"{key_prefix}_attempt{a.attempt_number}" if key_prefix else None):
            st.code(a.sql, language="sql")
            if a.validation_errors:
                st.error("Validation errors: " + "; ".join(a.validation_errors))
            if a.execution_error:
                st.error(f"Execution error: {a.execution_error}")


def render_transparency_body(resp: AnalysisResponse, key_prefix: str = "") -> None:
    """The content of the transparency panel, without the outer expander —
    used directly by the AI / Query Details page, which IS the deep-dive
    view and doesn't need to be collapsed by default."""
    if resp.is_multi_step:
        st.markdown(f"**Multi-step analysis** — {len(resp.sub_responses)} sub-question(s)")
        for i, sub in enumerate(resp.sub_responses, 1):
            st.markdown(f"**Step {i}: {sub.question}**")
            st.caption(f"Tables considered: {', '.join(sub.tables_used) or '—'}")
            if sub.intent:
                st.caption(f"Intent: categories={sub.intent.categories}, "
                           f"wants_ranking={sub.intent.wants_ranking}, wants_trend={sub.intent.wants_trend}")
            if sub.success:
                st.code(sub.final_sql, language="sql")
                st.caption(f"{sub.row_count} row(s) returned" + (" (truncated)" if sub.truncated else ""))
                st.dataframe(sub.dataframe.head(20), width="stretch", hide_index=True)
            else:
                st.error(f"Failed: {sub.error}")
            _render_attempts(sub, key_prefix=f"{key_prefix}_sub{i}")
    else:
        qr = resp.query_response
        if qr is None:
            st.info("No query was executed.")
            return
        st.caption(f"Tables considered: {', '.join(qr.tables_used) or '—'}")
        if qr.success:
            st.code(qr.final_sql, language="sql")
            st.caption(
                f"{qr.row_count} row(s) returned" + (" (truncated)" if qr.truncated else "")
                + f" · {resp.duration_ms}ms"
            )
        _render_attempts(qr, key_prefix=key_prefix)


def render_transparency_panel(resp: AnalysisResponse, key_prefix: str = "") -> None:
    """Collapsed-by-default transparency panel for use inline after a chat
    answer (Ask Data, Query History)."""
    with st.expander("🔍 How this was answered", expanded=False):
        render_transparency_body(resp, key_prefix=key_prefix)


def render_full_response(resp: AnalysisResponse, key_prefix: str = "") -> None:
    """One-stop renderer: chart + insights + data-quality notes + the
    collapsed transparency panel. Used by Ask Data and Query History."""
    if not resp.success:
        st.error(resp.error or "The analysis failed.")
        if not resp.is_multi_step and resp.query_response:
            _render_attempts(resp.query_response, key_prefix=key_prefix)
        return

    render_chart(resp)
    render_insights(resp)
    render_data_quality_notes(resp)
    render_transparency_panel(resp, key_prefix=key_prefix)
