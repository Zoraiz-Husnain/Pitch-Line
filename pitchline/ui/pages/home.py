"""Home page — overview, readiness, recent analyses, and last successful result."""

from __future__ import annotations

import html
from pathlib import Path

import streamlit as st

from pitchline.jobs import check_model_readiness, check_ollama_availability
from pitchline.ui.state import ROOT_DIR, get_services, navigate_to
from pitchline.ui.theme import (
    format_bytes,
    format_duration,
    render_brand_header,
    render_section_header,
    status_badge_html,
)


def render() -> None:
    repo, artifacts, manager = get_services()
    settings = repo.get_settings()

    render_brand_header("Tactics-room overview · persistent local match analysis")

    top_left, top_right = st.columns([3, 1])
    with top_left:
        st.write(
            "Select recorded football footage, run background player and ball tracking, "
            "and review evidence-grounded metrics and reports stored locally in SQLite."
        )
    with top_right:
        if st.button("New analysis", type="primary", use_container_width=True, key="home_new_analysis"):
            navigate_to("new_analysis")

    model_path = Path(settings.get("model_path", "yolo11s.pt"))
    if not model_path.is_absolute():
        model_path = ROOT_DIR / model_path
    model_status = check_model_readiness(model_path)
    ollama_status = check_ollama_availability(settings.get("ollama_url", "http://localhost:11434"))
    storage_summary = artifacts.get_storage_summary()
    recent_jobs = manager.list_jobs(limit=15)

    render_section_header("Environment", "System readiness", "Local weights, Ollama service, and storage")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("YOLO weights", "Ready" if model_status["ready"] else "Missing")
    c1.caption(model_status["message"])
    c2.metric("Ollama service", "Online" if ollama_status["available"] else "Offline")
    c2.caption(ollama_status["message"])
    c3.metric("Runtime storage", format_bytes(storage_summary["total_bytes"]))
    c3.caption(f"{storage_summary['job_count']} job folder(s), {storage_summary['file_count']} files")
    c4.metric("Recorded jobs", len(recent_jobs))
    c4.caption(f"Default profile: {settings.get('default_profile', 'balanced').title()}")

    last_ok = repo.get_last_successful_job()
    render_section_header("Latest baseline", "Last successful analysis", "Most recent completed run")
    if last_ok:
        result = repo.get_analysis_result(last_ok["id"])
        col_a, col_b = st.columns([3, 1])
        with col_a:
            badge = status_badge_html("completed")
            st.markdown(
                f"""
                <div class="pl-card">
                    <h3>{html.escape(last_ok.get('match_title') or last_ok['id'])} {badge}</h3>
                    <p>
                        <strong>Job:</strong> <code>{html.escape(last_ok['id'])}</code> ·
                        <strong>Video:</strong> {html.escape(last_ok.get('video_filename') or '')} ·
                        <strong>Elapsed:</strong> {format_duration(last_ok.get('elapsed_seconds'))}
                    </p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if result:
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Duration analyzed", f"{result['duration_seconds']:.1f}s")
                m2.metric("Player tracks", result["unique_player_tracks"])
                m3.metric("Ball visibility", f"{result['ball_visibility_percent']:.1f}%")
                m4.metric("Detection interval", f"every {result['detection_interval']} frames")
        with col_b:
            if st.button("Open workspace", use_container_width=True, key="home_open_last_ws"):
                navigate_to("workspace", job_id=last_ok["id"])
            if st.button("Open reports", use_container_width=True, key="home_open_last_rep"):
                navigate_to("reports", job_id=last_ok["id"])
    else:
        st.info("No completed analyses yet. Start a New analysis to run your first background job.")

    render_section_header("History", "Recent analyses", "All jobs persisted in SQLite")
    if not recent_jobs:
        st.caption("No jobs recorded yet.")
    else:
        for job in recent_jobs:
            with st.container(border=True):
                left, mid, right = st.columns([3, 2, 2])
                with left:
                    title = html.escape(job.get("match_title") or job.get("video_filename") or job["id"])
                    badge = status_badge_html(job["status"])
                    st.markdown(f"**{title}** {badge}", unsafe_allow_html=True)
                    st.caption(
                        f"Job {job['id']} · Video: {job.get('video_filename')} · "
                        f"Profile: {job.get('profile_name', 'custom')}"
                    )
                with mid:
                    pct = float(job.get("progress") or 0.0)
                    st.write(f"Stage: `{job.get('current_stage')}` ({pct:.0f}%)")
                    if job.get("error_message"):
                        st.caption(job["error_message"][:110])
                    else:
                        st.caption(f"Elapsed: {format_duration(job.get('elapsed_seconds'))}")
                with right:
                    b1, b2 = st.columns(2)
                    if b1.button("Monitor", key=f"home_mon_{job['id']}", use_container_width=True):
                        navigate_to("processing", job_id=job["id"])
                    if job["status"] == "completed":
                        if b2.button("Workspace", key=f"home_ws_{job['id']}", use_container_width=True):
                            navigate_to("workspace", job_id=job["id"])
                    else:
                        if b2.button("Inspect", key=f"home_insp_{job['id']}", use_container_width=True):
                            navigate_to("workspace", job_id=job["id"])
