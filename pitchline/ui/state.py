"""Shared UI state, SQLite-backed refresh recovery, and page navigation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import streamlit as st

from pitchline.artifacts import ArtifactService
from pitchline.db import DEFAULT_DB_PATH
from pitchline.jobs import JobManager
from pitchline.repository import PitchLineRepository

ROOT_DIR = Path(__file__).resolve().parent.parent.parent

PAGE_MAP: dict[str, str] = {}


@st.cache_resource
def get_services() -> tuple[PitchLineRepository, ArtifactService, JobManager]:
    """Initialize shared SQLite repository, artifact service, and job manager once."""
    repo = PitchLineRepository(ROOT_DIR / DEFAULT_DB_PATH)
    settings = repo.get_settings()
    output_dir = Path(settings.get("output_dir", "runtime"))
    if not output_dir.is_absolute():
        output_dir = ROOT_DIR / output_dir
    artifacts = ArtifactService(output_dir)
    manager = JobManager(repository=repo, artifacts=artifacts, project_root=ROOT_DIR)
    manager.recover_interrupted_jobs()
    return repo, artifacts, manager


def get_selected_job_id(manager: JobManager) -> str | None:
    """Resolve the active job ID from query params, session state, or latest SQLite job."""
    query_job = st.query_params.get("job")
    if isinstance(query_job, list):
        query_job = query_job[0] if query_job else None
    if query_job and manager.get_job_status(query_job) is not None:
        st.session_state["selected_job_id"] = query_job
        return query_job

    session_job = st.session_state.get("selected_job_id")
    if session_job and manager.get_job_status(session_job) is not None:
        st.query_params["job"] = session_job
        return session_job

    recent = manager.list_jobs(limit=1)
    if recent:
        job_id = recent[0]["id"]
        st.session_state["selected_job_id"] = job_id
        st.query_params["job"] = job_id
        return job_id
    return None


def set_selected_job_id(job_id: str | None) -> None:
    """Persist the selected job ID in both session state and URL query params."""
    st.session_state["selected_job_id"] = job_id
    if job_id:
        st.query_params["job"] = job_id
    elif "job" in st.query_params:
        del st.query_params["job"]


def register_pages(pages: dict[str, Any]) -> None:
    """Register st.Page objects so pages can navigate cleanly."""
    PAGE_MAP.clear()
    PAGE_MAP.update(pages)


def navigate_to(page_key: str, *, job_id: str | None = None) -> None:
    """Update selected job (when provided) and switch to the requested page."""
    if job_id is not None:
        set_selected_job_id(job_id)
    target = PAGE_MAP.get(page_key)
    if target is not None:
        st.switch_page(target)


def render_job_selector(
    manager: JobManager,
    *,
    key: str,
    label: str = "Selected analysis job",
) -> str | None:
    """Render a SQLite-backed job selector synced with query params."""
    jobs = manager.list_jobs(limit=50)
    if not jobs:
        return None
    job_ids = [j["id"] for j in jobs]
    lookup = {j["id"]: j for j in jobs}
    current_id = get_selected_job_id(manager)
    index = job_ids.index(current_id) if current_id in job_ids else 0

    def _fmt(jid: str) -> str:
        item = lookup[jid]
        title = item.get("match_title") or item.get("video_filename") or jid
        return f"{title} [{item['status'].upper()}] — {jid}"

    chosen = st.selectbox(label, options=job_ids, index=index, format_func=_fmt, key=key)
    if chosen != current_id:
        set_selected_job_id(chosen)
    return chosen
