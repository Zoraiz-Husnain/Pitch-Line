"""Reports page — deterministic reports, optional Ollama output, and exports."""

from __future__ import annotations

import html
import json

import streamlit as st

from pitchline.ui.state import get_selected_job_id, get_services, navigate_to, render_job_selector
from pitchline.ui.theme import render_brand_header, render_section_header, status_badge_html


def render() -> None:
    _, artifacts, manager = get_services()

    render_brand_header("Reports · deterministic findings, optional local LLM report, and exports")
    job_id = render_job_selector(manager, key="rep_job_selector")
    if job_id is None:
        job_id = get_selected_job_id(manager)

    if job_id is None:
        st.info("No analysis jobs recorded yet.")
        return

    view = manager.get_job_view(job_id)
    if view is None:
        st.warning("Selected job was not found.")
        return

    job = view["job"]
    result = view["result"]
    report = view["report"]
    prev_ok = view["previous_successful_job"]

    if job["status"] != "completed" or report is None or result is None:
        st.markdown(
            f"""
            <div class="pl-banner pl-banner-warn">
                {status_badge_html(job['status'])}
                <strong>No report is available for job <code>{html.escape(job['id'])}</code>.</strong>
                <br/>{html.escape(job.get('error_message') or f'Current status is {job["status"]}.')}
            </div>
            """,
            unsafe_allow_html=True,
        )
        if prev_ok is not None:
            st.markdown(
                f"""
                <div class="pl-banner">
                    {status_badge_html('previous')}
                    <strong>Previous successful report available:</strong>
                    {html.escape(prev_ok.get('match_title') or prev_ok['id'])}
                    (<code>{html.escape(prev_ok['id'])}</code>).
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button("Open previous successful report", key=f"rep_prev_{job_id}"):
                navigate_to("reports", job_id=prev_ok["id"])
        return

    agent_payload = report["payload"]
    metrics_payload = result["payload"]
    provider = agent_payload.get("provider", "local-rules")
    model = agent_payload.get("model") or "deterministic-local"
    fallback = agent_payload.get("fallback") or {}

    render_section_header("Provider", "Report generation metadata", f"Job {job['id']}")
    c1, c2, c3 = st.columns(3)
    c1.metric("Provider", provider)
    c2.metric("Model", model)
    c3.metric("Generated at", str(agent_payload.get("generated_at", ""))[:19].replace("T", " "))

    if fallback.get("used"):
        st.markdown(
            f"""
            <div class="pl-banner pl-banner-warn">
                <strong>Ollama fallback active:</strong>
                {html.escape(str(agent_payload.get('ollama_error') or 'Ollama service was unavailable.'))}
                Deterministic local rules generated the report below.
            </div>
            """,
            unsafe_allow_html=True,
        )
    elif provider == "ollama" and agent_payload.get("ollama_report"):
        render_section_header("Local LLM", f"Ollama report ({model})", "Generated from structured metrics JSON only")
        st.markdown(
            f"""
            <div class="pl-card">
                <h3>Generated report</h3>
                <p>{html.escape(str(agent_payload['ollama_report']))}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    render_section_header("Summary", "Human-readable match report")
    left, right = st.columns(2)
    with left:
        ma = agent_payload.get("match_analysis_agent", {})
        st.markdown(
            f"""
            <div class="pl-card">
                <h3>Match summary</h3>
                <p>{html.escape(str(ma.get('summary', '')))}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.expander("Technical evidence & raw counts", expanded=False):
            st.json(ma.get("evidence", {}))
    with right:
        hr = agent_payload.get("highlights_and_report_agent", {})
        st.markdown("#### Activity breakdown & highlights")
        st.markdown(str(hr.get("report", "")))
        reviewed = view.get("highlights") or []
        if reviewed:
            st.dataframe(
                [
                    {
                        "rank": h["rank"],
                        "track": f"Track #{h['track_id']}",
                        "window": (
                            f"{h['start_seconds']:.1f}s – {h['end_seconds']:.1f}s"
                            if h.get("start_seconds") is not None
                            else "--"
                        ),
                        "screen_movement": f"{h['movement_pixels']:.0f} px",
                        "status": h["review_status"].replace("_", " "),
                    }
                    for h in reviewed
                ],
                width="stretch",
                hide_index=True,
            )
            st.caption("Approve or dismiss candidates in Analysis workspace → Highlight review.")
        elif agent_payload.get("candidate_highlights"):
            st.dataframe(agent_payload["candidate_highlights"], width="stretch", hide_index=True)
        else:
            st.caption("No candidate highlights generated.")

    with st.expander("Report limitations", expanded=True):
        for item in agent_payload.get("limitations", []):
            st.write(f"- {item}")

    render_section_header("Export", "Save and download reports")
    job_paths = artifacts.get_job_paths(job["project_id"], job["match_id"], job["id"])
    e1, e2, e3 = st.columns(3)
    e1.download_button(
        "Download agent JSON",
        data=json.dumps(agent_payload, indent=2),
        file_name=f"{job['id']}_agent_results.json",
        mime="application/json",
        use_container_width=True,
    )
    e2.download_button(
        "Download metrics JSON",
        data=json.dumps(metrics_payload, indent=2),
        file_name=f"{job['id']}_metrics.json",
        mime="application/json",
        use_container_width=True,
    )
    if e3.button("Export Markdown to job folder", use_container_width=True, key=f"rep_export_md_{job_id}"):
        md_path = artifacts.export_markdown_report(job_paths, job, metrics_payload, agent_payload)
        st.success(f"Exported Markdown report to {md_path}")
