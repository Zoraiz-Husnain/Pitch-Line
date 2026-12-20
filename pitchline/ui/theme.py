"""Quiet football tactics-room visual theme and shared components for PitchLine."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

PITCHLINE_LOGO_SVG = """
<svg width="32" height="32" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg" aria-label="PitchLine mark">
  <rect x="2" y="4" width="28" height="24" rx="2" stroke="#1E6B4B" stroke-width="2" fill="#F5F5F1"/>
  <line x1="16" y1="4" x2="16" y2="28" stroke="#1E6B4B" stroke-width="1.5"/>
  <circle cx="16" cy="16" r="4.5" stroke="#1E6B4B" stroke-width="1.5" fill="none"/>
  <path d="M6 22 C11 19, 14 13, 24 10" stroke="#161B18" stroke-width="1.75" stroke-dasharray="2.5 2"/>
  <circle cx="24" cy="10" r="2.2" fill="#1E6B4B"/>
</svg>
""".strip()

_STATUS_LABELS: dict[str, tuple[str, str]] = {
    "queued": ("Queued", "status-queued"),
    "running": ("Running", "status-running"),
    "completed": ("Completed", "status-completed"),
    "failed": ("Failed", "status-failed"),
    "cancelled": ("Cancelled", "status-cancelled"),
    "interrupted": ("Interrupted", "status-interrupted"),
    "previous": ("Previous result", "status-previous"),
    "pending_review": ("Pending review", "status-queued"),
    "approved": ("Approved", "status-completed"),
    "dismissed": ("Dismissed", "status-cancelled"),
}


def inject_theme() -> None:
    """Inject the quiet tactics-room stylesheet using a 4px spacing grid."""
    st.markdown(
        """
        <style>
        :root {
            --pl-bg: #F5F5F1;
            --pl-surface: #FFFFFF;
            --pl-sidebar: #ECEEE9;
            --pl-border: #D5DDD7;
            --pl-ink: #161B18;
            --pl-muted: #525D57;
            --pl-accent: #1E6B4B;
            --pl-accent-soft: #E5EFEA;
            --pl-warn: #8A5A19;
            --pl-warn-bg: #FAF3E5;
            --pl-err: #8E2C2C;
            --pl-err-bg: #F9EBEB;
            --pl-neutral-bg: #EAECE8;
        }

        .stApp {
            background-color: var(--pl-bg);
            color: var(--pl-ink);
        }

        [data-testid="stSidebar"] {
            background-color: var(--pl-sidebar);
            border-right: 1px solid var(--pl-border);
        }

        [data-testid="stSidebar"] * {
            color: var(--pl-ink);
        }

        .block-container {
            max-width: 1200px;
            padding-top: 24px;
            padding-bottom: 48px;
        }

        /* Accessible focus states */
        button:focus-visible,
        a:focus-visible,
        input:focus-visible,
        select:focus-visible,
        textarea:focus-visible,
        [tabindex]:focus-visible {
            outline: 2px solid var(--pl-accent) !important;
            outline-offset: 2px !important;
        }

        .pl-topbar {
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 1px solid var(--pl-border);
            padding-bottom: 16px;
            margin-bottom: 24px;
        }

        .pl-brand {
            display: flex;
            align-items: center;
            gap: 12px;
        }

        .pl-brand-title {
            margin: 0;
            font-size: 1.5rem;
            font-weight: 700;
            letter-spacing: -0.02em;
            color: var(--pl-ink);
            line-height: 1.15;
        }

        .pl-brand-sub {
            margin: 4px 0 0;
            font-size: 0.9rem;
            color: var(--pl-muted);
        }

        .pl-section-head {
            margin: 24px 0 12px;
            padding-bottom: 8px;
            border-bottom: 1px solid var(--pl-border);
            display: flex;
            justify-content: space-between;
            align-items: baseline;
            gap: 16px;
        }

        .pl-eyebrow {
            font-size: 0.72rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.08em;
            color: var(--pl-accent);
            margin-bottom: 4px;
        }

        .pl-section-title {
            margin: 0;
            font-size: 1.15rem;
            font-weight: 650;
            color: var(--pl-ink);
        }

        .pl-section-caption {
            font-size: 0.85rem;
            color: var(--pl-muted);
            margin: 0;
        }

        .pl-card {
            background: var(--pl-surface);
            border: 1px solid var(--pl-border);
            border-radius: 4px;
            padding: 16px;
            margin-bottom: 12px;
        }

        .pl-card h3 {
            margin: 0 0 8px;
            font-size: 0.98rem;
            font-weight: 650;
            color: var(--pl-ink);
        }

        .pl-card p {
            margin: 0;
            color: var(--pl-muted);
            line-height: 1.5;
            font-size: 0.9rem;
        }

        [data-testid="stMetric"] {
            background: var(--pl-surface);
            border: 1px solid var(--pl-border);
            border-radius: 4px;
            padding: 12px 16px;
        }

        [data-testid="stMetricLabel"] {
            color: var(--pl-muted);
            font-size: 0.8rem;
        }

        [data-testid="stMetricValue"] {
            color: var(--pl-ink);
            font-size: 1.45rem;
        }

        .pl-status {
            display: inline-block;
            font-size: 0.74rem;
            font-weight: 650;
            letter-spacing: 0.03em;
            padding: 2px 8px;
            border-radius: 3px;
            border: 1px solid transparent;
            text-transform: uppercase;
            vertical-align: middle;
        }

        .status-queued {
            background: var(--pl-neutral-bg);
            color: var(--pl-muted);
            border-color: var(--pl-border);
        }

        .status-running {
            background: var(--pl-accent-soft);
            color: var(--pl-accent);
            border-color: #B4D2C4;
        }

        .status-completed {
            background: var(--pl-accent-soft);
            color: var(--pl-accent);
            border-color: #B4D2C4;
        }

        .status-failed {
            background: var(--pl-err-bg);
            color: var(--pl-err);
            border-color: #E2B8B8;
        }

        .status-cancelled {
            background: var(--pl-warn-bg);
            color: var(--pl-warn);
            border-color: #E2CCA7;
        }

        .status-interrupted {
            background: var(--pl-warn-bg);
            color: var(--pl-warn);
            border-color: #E2CCA7;
        }

        .status-previous {
            background: var(--pl-neutral-bg);
            color: var(--pl-ink);
            border-color: var(--pl-border);
        }

        .pl-banner {
            border-left: 3px solid var(--pl-border);
            background: var(--pl-surface);
            border-top: 1px solid var(--pl-border);
            border-right: 1px solid var(--pl-border);
            border-bottom: 1px solid var(--pl-border);
            border-radius: 4px;
            padding: 12px 16px;
            margin: 12px 0;
        }

        .pl-banner-warn {
            border-left-color: var(--pl-warn);
            background: var(--pl-warn-bg);
        }

        .pl-banner-err {
            border-left-color: var(--pl-err);
            background: var(--pl-err-bg);
        }

        .pl-banner-ok {
            border-left-color: var(--pl-accent);
            background: var(--pl-accent-soft);
        }

        div[data-testid="stButton"] button[kind="primary"] {
            background-color: var(--pl-accent);
            border-color: var(--pl-accent);
            color: #FFFFFF;
            border-radius: 4px;
        }

        div[data-testid="stButton"] button[kind="secondary"] {
            border-radius: 4px;
            border-color: var(--pl-border);
        }

        .pl-footer {
            border-top: 1px solid var(--pl-border);
            margin-top: 32px;
            padding-top: 12px;
            font-size: 0.78rem;
            color: var(--pl-muted);
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_brand_header(subtitle: str) -> None:
    """Render the flat PitchLine header with the geometric pitch-line SVG mark."""
    safe_sub = html.escape(subtitle)
    st.markdown(
        f"""
        <div class="pl-topbar">
            <div class="pl-brand">
                {PITCHLINE_LOGO_SVG}
                <div>
                    <div class="pl-brand-title">PitchLine</div>
                    <div class="pl-brand-sub">{safe_sub}</div>
                </div>
            </div>
            <span class="pl-status status-previous">Local tactics room</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def status_badge_html(status: str) -> str:
    """Return HTML for a crisp rectangular status badge."""
    label, css_class = _STATUS_LABELS.get(status, (status.title(), "status-queued"))
    return f'<span class="pl-status {css_class}">{html.escape(label)}</span>'


def render_section_header(eyebrow: str, title: str, caption: str = "") -> None:
    """Render a structured section header."""
    st.markdown(
        f"""
        <div class="pl-section-head">
            <div>
                <div class="pl-eyebrow">{html.escape(eyebrow)}</div>
                <h2 class="pl-section-title">{html.escape(title)}</h2>
            </div>
            <p class="pl-section-caption">{html.escape(caption)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def format_duration(seconds: float | None) -> str:
    """Format seconds cleanly for display."""
    if seconds is None:
        return "--"
    secs = max(0.0, float(seconds))
    if secs < 60:
        return f"{secs:.1f}s"
    mins, rem = divmod(int(secs), 60)
    return f"{mins}m {rem:02d}s"


def format_bytes(num_bytes: int | float) -> str:
    """Format byte sizes into KB/MB/GB."""
    value = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024.0
    return f"{value:.1f} GB"


def format_job_label(job: dict[str, Any]) -> str:
    """Return a concise readable label for job selectors."""
    title = job.get("match_title") or job.get("video_filename") or job["id"]
    status = str(job.get("status", "")).upper()
    created = str(job.get("created_at", ""))[:19].replace("T", " ")
    return f"{title} [{status}] ({created}) — {job['id']}"
