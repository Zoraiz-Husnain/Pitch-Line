"""Processing monitor page — live SQLite-backed progress, event log, and cancellation."""

from __future__ import annotations

import html

import streamlit as st

from pitchline.ui.state import get_selected_job_id, get_services, navigate_to, render_job_selector
from pitchline.ui.theme import (
    format_duration,
    render_brand_header,
    render_section_header,
    status_badge_html,
)


def _render_job_monitor(job_id: str) -> None:
    repo, _, manager = get_services()
    settings = repo.get_settings()
    view = manager.get_job_view(job_id)
    if view is None:
        st.warning("Selected job was not found in SQLite.")
        return

    job = view["job"]
    events = view["events"]
    prev_ok = view["previous_successful_job"]
    status = job["status"]
    is_active = status in {"queued", "running"}

    st.markdown(
        f"""
        <div class="pl-card">
            <h3>{html.escape(job.get('match_title') or job['id'])} {status_badge_html(status)}</h3>
            <p>
                <strong>Job ID:</strong> <code>{html.escape(job['id'])}</code> ·
                <strong>Video:</strong> {html.escape(job.get('video_filename') or job['input_video_path'])} ·
                <strong>Profile:</strong> {html.escape(job.get('profile_name') or 'custom')}
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    pct = max(0.0, min(100.0, float(job.get("progress") or 0.0)))
    st.progress(pct / 100.0, text=f"Stage: {job.get('current_stage', 'queued')} ({pct:.1f}%)")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Current stage", str(job.get("current_stage", "queued")))
    frames_done = int(job.get("frames_processed") or 0)
    total_frames = int(job.get("total_frames") or 0)
    m2.metric("Frames processed", f"{frames_done} / {total_frames}" if total_frames else str(frames_done))
    m3.metric("Elapsed time", format_duration(job.get("elapsed_seconds")))
    m4.metric("Estimated remaining", format_duration(job.get("eta_seconds")) if is_active else "--")

    if is_active:
        c_cancel, c_refresh = st.columns([1, 3])
        if c_cancel.button("Cancel job", type="secondary", use_container_width=True, key=f"proc_cancel_{job_id}"):
            manager.cancel_job(job_id)
            st.rerun()
        c_refresh.caption("Progress is persisted in SQLite. Refreshing the browser keeps this view attached.")

    if status == "completed":
        st.markdown(
            '<div class="pl-banner pl-banner-ok"><strong>Completed:</strong> Tracking, metrics, and reports are ready.</div>',
            unsafe_allow_html=True,
        )
        b1, b2 = st.columns(2)
        if b1.button("Open analysis workspace", type="primary", use_container_width=True, key=f"proc_ws_{job_id}"):
            navigate_to("workspace", job_id=job_id)
        if b2.button("Open reports", use_container_width=True, key=f"proc_rep_{job_id}"):
            navigate_to("reports", job_id=job_id)

    elif status == "failed":
        st.markdown(
            f"""
            <div class="pl-banner pl-banner-err">
                <strong>Job failed ({html.escape(job.get('error_type') or 'Error')}):</strong>
                {html.escape(job.get('error_message') or 'Processing failed.')}
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Configure new analysis", use_container_width=True, key=f"proc_retry_{job_id}"):
            navigate_to("new_analysis")

    elif status in {"cancelled", "interrupted"}:
        label = "Cancelled" if status == "cancelled" else "Interrupted"
        st.markdown(
            f"""
            <div class="pl-banner pl-banner-warn">
                <strong>{label}:</strong>
                {html.escape(job.get('error_message') or 'Processing did not complete.')}
                No results were finalized for this job.
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Start another analysis", use_container_width=True, key=f"proc_new_{job_id}"):
            navigate_to("new_analysis")

    if not is_active and status != "completed" and prev_ok is not None:
        st.markdown(
            f"""
            <div class="pl-banner">
                {status_badge_html('previous')}
                <strong>Separate prior successful job available:</strong>
                {html.escape(prev_ok.get('match_title') or prev_ok['id'])}
                (<code>{html.escape(prev_ok['id'])}</code>). Not shown as results for this job.
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("View previous successful job", key=f"proc_prev_{job_id}"):
            navigate_to("workspace", job_id=prev_ok["id"])

    if settings.get("show_event_log", True):
        render_section_header("Execution log", "Job event history", f"{len(events)} recorded events")
        if not events:
            st.caption("No events logged yet.")
        else:
            log_lines = [
                f"[{ev['timestamp'][:19].replace('T', ' ')}] [{ev['level'].upper()}] ({ev['stage']}) {ev['message']}"
                for ev in events
            ]
            st.code("\n".join(log_lines), language="text")


def render() -> None:
    repo, _, manager = get_services()
    settings = repo.get_settings()

    render_brand_header("Processing monitor · background worker status and SQLite recovery")
    job_id = render_job_selector(manager, key="proc_job_selector")
    if job_id is None:
        job_id = get_selected_job_id(manager)

    if job_id is None:
        st.info("No jobs exist yet. Go to New analysis to start processing a video.")
        if st.button("Go to New analysis", type="primary"):
            navigate_to("new_analysis")
        return

    job = manager.get_job_status(job_id)
    is_active = job is not None and job["status"] in {"queued", "running"}

    if is_active:
        poll_interval = max(1.0, float(settings.get("poll_interval_seconds", 1.5)))

        @st.fragment(run_every=poll_interval)
        def _live_panel() -> None:
            _render_job_monitor(job_id)

        _live_panel()
    else:
        _render_job_monitor(job_id)
