"""New analysis page — video input, profile selection, estimation, and job submission."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from pitchline.config import MIN_IMAGE_SIZE
from pitchline.exceptions import PitchLineError
from pitchline.jobs import (
    PROCESSING_PROFILES,
    estimate_processing_info,
    list_local_videos,
    probe_video_metadata,
)
from pitchline.ui.state import ROOT_DIR, get_services, navigate_to
from pitchline.ui.theme import (
    format_bytes,
    format_duration,
    render_brand_header,
    render_section_header,
)


def render() -> None:
    repo, artifacts, manager = get_services()
    settings = repo.get_settings()

    render_brand_header("New analysis · configure video, profile, and outputs")

    projects = repo.list_projects()
    project_names = {p["id"]: p["name"] for p in projects}
    project_ids = list(project_names.keys())

    render_section_header("1 · Match context", "Project and match details")
    col_p, col_m = st.columns(2)
    with col_p:
        selected_project_id = st.selectbox(
            "Project",
            options=project_ids,
            format_func=lambda pid: project_names[pid],
            key="na_project_id",
        )
    with col_m:
        match_title = st.text_input(
            "Match title",
            value="",
            placeholder="Optional (defaults to video filename)",
            key="na_match_title",
        )

    render_section_header("2 · Video source", "Upload footage or choose a local video file")
    source_mode = st.radio(
        "Video input method",
        options=["Local project file", "Upload video file"],
        horizontal=True,
        key="na_source_mode",
    )

    selected_video_path: Path | None = None
    uploaded_file = None
    if source_mode == "Upload video file":
        uploaded_file = st.file_uploader(
            "Choose a football video (MP4, MOV, AVI, MKV)",
            type=["mp4", "mov", "avi", "mkv"],
            key="na_uploaded_video",
        )
        if uploaded_file is not None:
            st.video(uploaded_file)
            st.caption(f"Staged upload: {uploaded_file.name} ({format_bytes(uploaded_file.size)})")
    else:
        local_videos = list_local_videos(ROOT_DIR)
        local_options = [str(p) for p in local_videos] + ["Custom path..."]
        choice = st.selectbox(
            "Available local videos",
            options=local_options,
            format_func=lambda p: Path(p).name if p != "Custom path..." else p,
            key="na_local_choice",
        )
        if choice == "Custom path...":
            custom_raw = st.text_input(
                "Local video file path",
                value=str(ROOT_DIR / "match_video.mp4"),
                key="na_custom_video_path",
            )
            if custom_raw.strip():
                selected_video_path = Path(custom_raw.strip())
                if not selected_video_path.is_absolute():
                    selected_video_path = ROOT_DIR / selected_video_path
        elif choice:
            selected_video_path = Path(choice)

    video_meta: dict = {}
    if selected_video_path is not None:
        video_meta = probe_video_metadata(selected_video_path)
        if video_meta.get("readable"):
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Resolution", f"{video_meta['width']}x{video_meta['height']}")
            m2.metric("Frame rate", f"{video_meta['fps']:.1f} FPS")
            m3.metric("Total frames", f"{video_meta['total_frames']}")
            m4.metric("Duration", format_duration(video_meta.get("duration_seconds")))
        else:
            st.warning(video_meta.get("error", "Selected video path is not readable."))

    render_section_header("3 · Processing profile", "Choose speed vs. temporal density")
    profile_keys = list(PROCESSING_PROFILES.keys())
    default_profile = settings.get("default_profile", "balanced")
    default_idx = profile_keys.index(default_profile) if default_profile in profile_keys else 1
    profile_key = st.radio(
        "Profile",
        options=profile_keys,
        index=default_idx,
        horizontal=True,
        format_func=lambda k: PROCESSING_PROFILES[k]["label"],
        key="na_profile",
    )
    st.caption(PROCESSING_PROFILES[profile_key]["description"])

    profile_defaults = PROCESSING_PROFILES[profile_key]
    is_custom = profile_key == "custom"

    c_dur, c_prev, c_prev_dur = st.columns(3)
    with c_dur:
        max_seconds = st.number_input(
            "Maximum duration (seconds)",
            min_value=1,
            max_value=3600,
            value=30,
            step=5,
            help="Use 10-30s for quick validation or up to 3600s for full halves.",
            key="na_max_seconds",
        )
    with c_prev:
        render_preview = st.checkbox(
            "Render annotated preview video",
            value=False,
            key="na_render_preview",
        )
    with c_prev_dur:
        preview_seconds = st.number_input(
            "Preview duration (seconds)",
            min_value=1,
            max_value=120,
            value=10,
            step=5,
            disabled=not render_preview,
            key="na_preview_seconds",
        )

    default_model_path = str(settings.get("model_path", "yolo11s.pt"))
    default_device = str(settings.get("device", "auto"))

    with st.expander("Advanced processing & output settings", expanded=is_custom):
        a1, a2, a3, a4 = st.columns(4)
        detect_every = a1.number_input(
            "Detect every N frames",
            min_value=1,
            max_value=60,
            value=int(profile_defaults["detect_every"]),
            disabled=not is_custom,
            key="na_detect_every",
        )
        image_size = a2.select_slider(
            "Inference image size",
            options=[480, 640, 960],
            value=int(profile_defaults["image_size"]),
            disabled=not is_custom,
            key="na_image_size",
        )
        confidence = a3.slider(
            "Player confidence",
            min_value=0.05,
            max_value=0.95,
            value=float(profile_defaults["confidence"]),
            step=0.05,
            disabled=not is_custom,
            key="na_confidence",
        )
        ball_confidence = a4.slider(
            "Ball confidence",
            min_value=0.03,
            max_value=0.60,
            value=float(profile_defaults.get("ball_confidence", 0.08)),
            step=0.02,
            disabled=not is_custom,
            key="na_ball_confidence",
        )
        iou_threshold = st.slider(
            "IoU threshold",
            min_value=0.10,
            max_value=0.95,
            value=float(profile_defaults["iou_threshold"]),
            step=0.05,
            disabled=not is_custom,
            key="na_iou",
        )

        m_col, d_col = st.columns(2)
        model_path_input = m_col.text_input("YOLO model path", value=default_model_path, key="na_model_path")
        device_options = ["auto", "cpu", "cuda", "mps"]
        device_idx = device_options.index(default_device) if default_device in device_options else 0
        device = d_col.selectbox("Compute device", options=device_options, index=device_idx, key="na_device")

        o1, o2 = st.columns(2)
        use_ollama = o1.checkbox("Enable optional Ollama report", value=True, key="na_use_ollama")
        ollama_model = o2.text_input(
            "Ollama model",
            value=str(settings.get("ollama_model", "qwen2.5:0.5b")),
            disabled=not use_ollama,
            key="na_ollama_model",
        )
        st.caption(
            "Outputs are stored under runtime/projects/<project>/matches/<match>/jobs/<job-id>/. "
            "Only structured metrics are sent to Ollama when enabled; local fallback always runs."
        )

    effective_detect = int(detect_every if is_custom else profile_defaults["detect_every"])
    effective_imgsz = int(image_size if is_custom else profile_defaults["image_size"])
    effective_conf = float(confidence if is_custom else profile_defaults["confidence"])
    effective_ball_conf = float(ball_confidence if is_custom else profile_defaults.get("ball_confidence", 0.08))
    effective_iou = float(iou_threshold if is_custom else profile_defaults["iou_threshold"])

    if effective_imgsz < MIN_IMAGE_SIZE:
        st.error(f"Inference image size must be at least {MIN_IMAGE_SIZE}.")

    if video_meta.get("readable"):
        est = estimate_processing_info(
            video_meta,
            detect_every=effective_detect,
            image_size=effective_imgsz,
            max_seconds=float(max_seconds),
            render_preview=bool(render_preview),
        )
        st.markdown(
            f"""
            <div class="pl-banner">
                <strong>Estimated workload:</strong> {est['summary']} ·
                <strong>Estimated CPU time:</strong> ~{format_duration(est['estimated_seconds'])}
            </div>
            """,
            unsafe_allow_html=True,
        )

    if st.button("Start background analysis", type="primary", use_container_width=True, key="na_start"):
        try:
            resolved_source_type = "upload" if source_mode == "Upload video file" else "local"
            if source_mode == "Upload video file":
                if uploaded_file is None:
                    st.error("Upload a video file first or switch to Local project file.")
                    st.stop()
                staged_match = repo.create_match(
                    selected_project_id,
                    match_title.strip() or Path(uploaded_file.name).stem,
                )
                staged_path = artifacts.save_uploaded_video(
                    selected_project_id,
                    staged_match["id"],
                    uploaded_file.name,
                    uploaded_file.getbuffer(),
                )
                target_match_id = staged_match["id"]
                target_video = staged_path
            else:
                if selected_video_path is None:
                    st.error("Select or enter a local video file path.")
                    st.stop()
                target_match_id = None
                target_video = selected_video_path

            resolved_model = Path(model_path_input.strip() or "yolo11s.pt")
            if not resolved_model.is_absolute():
                resolved_model = ROOT_DIR / resolved_model

            job = manager.submit_job(
                source_video=target_video,
                project_id=selected_project_id,
                project_name=project_names[selected_project_id],
                match_id=target_match_id,
                match_title=match_title,
                source_type=resolved_source_type,
                profile_name=profile_key,
                model_path=resolved_model,
                confidence=effective_conf,
                ball_confidence=effective_ball_conf,
                iou_threshold=effective_iou,
                detect_every=effective_detect,
                image_size=effective_imgsz,
                max_seconds=float(max_seconds),
                analysis_only=not bool(render_preview),
                preview_max_seconds=float(preview_seconds) if render_preview else None,
                device=device,
                use_ollama=bool(use_ollama),
                ollama_model=ollama_model.strip() or "qwen2.5:0.5b",
                ollama_base_url=str(settings.get("ollama_url", "http://localhost:11434")),
            )
            navigate_to("processing", job_id=job["id"])
        except PitchLineError as exc:
            st.error(exc.to_user_message())
        except Exception as exc:
            st.error(f"Could not start background job ({type(exc).__name__}): {exc}")
