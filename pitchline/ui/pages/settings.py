"""Settings page — persistent SQLite application preferences."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from pitchline.db import SCHEMA_VERSION
from pitchline.jobs import PROCESSING_PROFILES, check_model_readiness, check_ollama_availability
from pitchline.ui.state import ROOT_DIR, get_services
from pitchline.ui.theme import format_bytes, render_brand_header, render_section_header


def render() -> None:
    repo, artifacts, _ = get_services()
    settings = repo.get_settings()

    render_brand_header("Settings · defaults, Ollama connection, device, and storage retention")

    profile_options = [k for k in PROCESSING_PROFILES.keys() if k != "custom"]
    device_options = ["auto", "cpu", "cuda", "mps"]

    with st.form("pitchline_settings_form"):
        render_section_header("Defaults", "Processing & model configuration")
        c1, c2 = st.columns(2)
        default_profile = c1.selectbox(
            "Default processing profile",
            options=profile_options,
            index=profile_options.index(settings["default_profile"])
            if settings.get("default_profile") in profile_options
            else 1,
            format_func=lambda k: PROCESSING_PROFILES[k]["label"],
        )
        device = c2.selectbox(
            "Compute device selection",
            options=device_options,
            index=device_options.index(settings["device"])
            if settings.get("device") in device_options
            else 0,
        )

        m_col, o_col = st.columns(2)
        model_path = m_col.text_input("Default YOLO model path", value=str(settings.get("model_path", "yolo11s.pt")))
        output_dir = o_col.text_input("Default artifact output directory", value=str(settings.get("output_dir", "runtime")))

        render_section_header("Local LLM", "Optional Ollama reporting")
        ol1, ol2 = st.columns(2)
        ollama_url = ol1.text_input("Ollama base URL", value=str(settings.get("ollama_url", "http://localhost:11434")))
        ollama_model = ol2.text_input("Default Ollama model", value=str(settings.get("ollama_model", "qwen2.5:0.5b")))

        render_section_header("Preferences", "Retention and live feedback")
        p1, p2, p3 = st.columns(3)
        retention_days = p1.number_input(
            "Artifact retention target (days, 0 = keep all)",
            min_value=0,
            max_value=3650,
            value=int(settings.get("retention_days", 0)),
            step=1,
        )
        poll_interval = p2.number_input(
            "Processing poll interval (seconds)",
            min_value=1.0,
            max_value=10.0,
            value=float(settings.get("poll_interval_seconds", 1.5)),
            step=0.5,
        )
        show_event_log = p3.checkbox(
            "Show worker event log on Processing page",
            value=bool(settings.get("show_event_log", True)),
        )

        submitted = st.form_submit_button("Save settings", type="primary")
        if submitted:
            repo.update_settings(
                {
                    "default_profile": default_profile,
                    "model_path": model_path.strip() or "yolo11s.pt",
                    "output_dir": output_dir.strip() or "runtime",
                    "ollama_url": ollama_url.strip() or "http://localhost:11434",
                    "ollama_model": ollama_model.strip() or "qwen2.5:0.5b",
                    "device": device,
                    "retention_days": int(retention_days),
                    "poll_interval_seconds": float(poll_interval),
                    "show_event_log": bool(show_event_log),
                }
            )
            st.success("Settings saved to SQLite.")

    render_section_header("Diagnostics", "Live local environment check")
    resolved_model = Path(model_path)
    if not resolved_model.is_absolute():
        resolved_model = ROOT_DIR / resolved_model
    model_info = check_model_readiness(resolved_model)
    ollama_info = check_ollama_availability(ollama_url)
    storage = artifacts.get_storage_summary()

    d1, d2, d3 = st.columns(3)
    d1.metric("Model file", "Ready" if model_info["ready"] else "Missing")
    d1.caption(model_info["message"])
    d2.metric("Ollama endpoint", "Reachable" if ollama_info["available"] else "Offline")
    d2.caption(ollama_info["message"])
    d3.metric("Artifacts on disk", format_bytes(storage["total_bytes"]))
    d3.caption(f"SQLite DB: {repo.db_path} (schema v{SCHEMA_VERSION})")
