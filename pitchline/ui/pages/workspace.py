"""Analysis workspace — overview, interactive analytics, highlight review, and frame inspection."""

from __future__ import annotations

import html
from bisect import bisect_left
from pathlib import Path
from typing import Any

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from pitchline.analytics import (
    annotate_frame,
    build_heatmap,
    build_positions,
    build_timeline,
    find_record,
    frames_in_window,
    get_video_dimensions,
    load_tracking_file,
    rank_tracks_by_movement,
    read_video_frame,
    sampled_frames,
)
from pitchline.exceptions import PitchLineError
from pitchline.review import HighlightReviewService
from pitchline.ui.state import get_selected_job_id, get_services, navigate_to, render_job_selector
from pitchline.ui.theme import (
    format_bytes,
    format_duration,
    render_brand_header,
    render_section_header,
    status_badge_html,
)

SECTIONS = ["Overview", "Trajectories", "Heatmap", "Timeline", "Highlight review", "Frame inspector"]
TRACK_PALETTE = ["#1E6B4B", "#161B18", "#8A5A19", "#4E7F9A", "#7A8B83", "#B07D3C", "#2F4F3F", "#9AA79F"]
REVIEW_COLORS = {"pending_review": "#9AA79F", "approved": "#1E6B4B", "dismissed": "#B07D3C"}
PIXEL_NOTE = "All positions and movement are image pixels from a moving broadcast camera, not pitch metres."


# ----------------------------------------------------------------------
# Cached data access
# ----------------------------------------------------------------------
@st.cache_data(show_spinner=False, max_entries=8)
def _cached_tracking(path: str, mtime: float) -> dict[str, Any]:
    return load_tracking_file(path)


@st.cache_data(show_spinner=False, max_entries=96)
def _cached_frame(path: str, frame_index: int, mtime: float) -> np.ndarray:
    return read_video_frame(path, frame_index)


def _get_frame(video_path: Path, frame_index: int) -> np.ndarray:
    return _cached_frame(str(video_path), int(frame_index), video_path.stat().st_mtime)


def _fmt_ts(seconds: float | None) -> str:
    if seconds is None:
        return "--:--"
    secs = max(0.0, float(seconds))
    minutes, rem = divmod(secs, 60)
    return f"{int(minutes):02d}:{rem:04.1f}"


# ----------------------------------------------------------------------
# Navigation helpers (section + frame jumps)
# ----------------------------------------------------------------------
def _keys(job_id: str) -> dict[str, str]:
    return {
        "section": f"ws_section_{job_id}",
        "pending_section": f"ws_pending_section_{job_id}",
        "frame_idx": f"ws_frame_idx_{job_id}",
        "focus": f"ws_focus_{job_id}",
        "clip": f"ws_clip_{job_id}",
        "timeline_pick": f"ws_timeline_last_pick_{job_id}",
    }


def _frame_to_index(frames: list[int], frame: int) -> int:
    if not frames:
        return 0
    pos = bisect_left(frames, int(frame))
    if pos >= len(frames):
        return len(frames) - 1
    if pos > 0 and abs(frames[pos - 1] - frame) <= abs(frames[pos] - frame):
        return pos - 1
    return pos


def _queue_jump(job_id: str, frames: list[int], frame: int, *, focus: int | None = None, clip: str | None = None) -> None:
    """Queue a jump to the Frame inspector; applied before widgets render on the next run."""
    keys = _keys(job_id)
    st.session_state[keys["pending_section"]] = "Frame inspector"
    st.session_state[f"{keys['frame_idx']}_pending"] = _frame_to_index(frames, frame)
    st.session_state[f"{keys['focus']}_pending"] = focus
    st.session_state[f"{keys['clip']}_pending"] = clip


def _apply_pending(job_id: str) -> None:
    keys = _keys(job_id)
    pending_section = st.session_state.pop(keys["pending_section"], None)
    if pending_section:
        st.session_state[keys["section"]] = pending_section
    for name in ("frame_idx", "focus", "clip"):
        pending_key = f"{keys[name]}_pending"
        if pending_key in st.session_state:
            st.session_state[keys[name]] = st.session_state.pop(pending_key)


# ----------------------------------------------------------------------
# Sections
# ----------------------------------------------------------------------
def _render_overview(job: dict, result: dict, report: dict | None, artifacts: list[dict]) -> None:
    payload = result["payload"]
    core = payload.get("metrics", payload)
    players = core.get("players", [])

    render_section_header("Footage", "Video playback", "Original footage and optional annotated preview")
    source_path = Path(job["input_video_path"])
    preview_path = Path(job["preview_output_path"]) if job.get("preview_output_path") else None
    has_preview = preview_path is not None and preview_path.exists()
    if has_preview and source_path.exists():
        choice = st.radio(
            "Video stream",
            options=["Annotated preview", "Original input"],
            horizontal=True,
            key=f"ws_vid_choice_{job['id']}",
        )
        st.video(str(preview_path if choice == "Annotated preview" else source_path))
    elif has_preview:
        st.video(str(preview_path))
    elif source_path.exists():
        st.video(str(source_path))
        st.caption("Annotated preview was not requested for this run (analysis-only mode).")
    else:
        st.warning(f"Source video file is no longer at {source_path}.")

    render_section_header("Measured metrics", "Tracking summary", "Sampled detections in image pixels")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Duration analyzed", f"{result['duration_seconds']:.1f}s")
    m2.metric("Player tracks", result["unique_player_tracks"])
    m3.metric("Ball visibility", f"{result['ball_visibility_percent']:.1f}%")
    m4.metric("Detection interval", f"every {result['detection_interval']} frames")
    for warn in result.get("warnings", []):
        st.warning(warn)

    if report:
        st.markdown(
            f"""<div class="pl-card"><h3>Match analysis summary</h3>
            <p>{html.escape(report['summary'])}</p></div>""",
            unsafe_allow_html=True,
        )

    render_section_header("Tracks", "Top tracked trajectories", "Sorted by estimated image-pixel movement")
    if players:
        st.dataframe(players[:25], width="stretch", hide_index=True)
    else:
        st.caption("No player tracks were detected in the sampled frames.")

    with st.expander("Limitations & measurement scope", expanded=False):
        for item in result.get("limitations", []):
            st.write(f"- {item}")

    render_section_header("Metadata & files", "Job metadata and artifacts", f"Directory: {job['job_dir']}")
    left, right = st.columns(2)
    with left:
        st.json(
            {
                "job_id": job["id"],
                "schema_version": result["schema_version"],
                "created_at": job["created_at"],
                "started_at": job["started_at"],
                "completed_at": job["completed_at"],
                "config": job["config"],
            },
            expanded=False,
        )
    with right:
        if artifacts:
            st.dataframe(
                [{"kind": a["kind"], "size": format_bytes(a["size_bytes"]), "path": a["file_path"]} for a in artifacts],
                width="stretch",
                hide_index=True,
            )
        if st.button("Open full reports & exports", type="primary", width="stretch", key=f"ws_open_rep_{job['id']}"):
            navigate_to("reports", job_id=job["id"])


def _render_trajectories(job_id: str, tracking: dict) -> None:
    width, height, _ = get_video_dimensions(tracking)
    ranked = rank_tracks_by_movement(tracking)
    render_section_header("Trajectories", "Track paths in the image frame", PIXEL_NOTE)
    if not ranked:
        st.info("No player tracks were detected in the sampled frames.")
        return

    track_ids = [r["track_id"] for r in ranked]
    labels = {r["track_id"]: f"Track #{r['track_id']} ({r['movement_pixels']:.0f} px, {r['visible_samples']} samples)" for r in ranked}
    c1, c2, c3 = st.columns([3, 1, 1])
    selected = c1.multiselect(
        "Tracks to display (ranked by image movement)",
        options=track_ids,
        default=track_ids[: min(5, len(track_ids))],
        format_func=lambda t: labels[t],
        key=f"ws_traj_tracks_{job_id}",
    )
    min_samples = c2.number_input("Min samples", min_value=1, max_value=200, value=3, key=f"ws_traj_min_{job_id}")
    show_ball = c3.checkbox("Overlay ball", value=True, key=f"ws_traj_ball_{job_id}")

    positions = [p for p in build_positions(tracking, kind="players") if p["track_id"] in set(selected)]
    sample_counts = {r["track_id"]: r["visible_samples"] for r in ranked}
    positions = [p for p in positions if sample_counts.get(p["track_id"], 0) >= int(min_samples)]
    if not positions:
        st.caption("No selected tracks meet the minimum sample filter.")
        return

    df = pd.DataFrame(positions)
    df["track"] = "Track #" + df["track_id"].astype(str)
    x_scale = alt.Scale(domain=[0, width or float(df["x"].max())], nice=False)
    y_scale = alt.Scale(domain=[0, height or float(df["y"].max())], reverse=True, nice=False)
    legend_pick = alt.selection_point(fields=["track"], bind="legend")

    lines = (
        alt.Chart(df)
        .mark_line(strokeWidth=1.8, point=alt.OverlayMarkDef(size=22, filled=True))
        .encode(
            x=alt.X("x:Q", scale=x_scale, title="Image x (px)"),
            y=alt.Y("y:Q", scale=y_scale, title="Image y (px)"),
            color=alt.Color("track:N", scale=alt.Scale(range=TRACK_PALETTE), title="Track"),
            detail="track:N",
            order="frame:Q",
            opacity=alt.condition(legend_pick, alt.value(0.95), alt.value(0.12)),
            tooltip=[
                alt.Tooltip("track:N"),
                alt.Tooltip("timestamp_seconds:Q", title="Time (s)", format=".2f"),
                alt.Tooltip("frame:Q"),
                alt.Tooltip("x:Q", format=".0f"),
                alt.Tooltip("y:Q", format=".0f"),
                alt.Tooltip("confidence:Q", format=".2f"),
            ],
        )
        .add_params(legend_pick)
    )
    layers = [lines]
    if show_ball:
        ball = build_positions(tracking, kind="ball")
        if ball:
            ball_df = pd.DataFrame(ball)
            layers.append(
                alt.Chart(ball_df)
                .mark_point(shape="circle", size=60, color="#B07D3C", filled=False, strokeWidth=2)
                .encode(
                    x=alt.X("x:Q", scale=x_scale),
                    y=alt.Y("y:Q", scale=y_scale),
                    tooltip=[alt.Tooltip("timestamp_seconds:Q", title="Ball time (s)", format=".2f"), "frame:Q"],
                )
            )
        else:
            st.caption("No ball detections survived the confidence and tracking filters for this run.")

    chart = alt.layer(*layers).properties(height=460).interactive()
    st.altair_chart(chart, width="stretch")
    st.caption("Click legend entries to isolate a track. Scroll to zoom, drag to pan, double-click to reset.")


def _render_heatmap(job_id: str, tracking: dict) -> None:
    width, height, _ = get_video_dimensions(tracking)
    render_section_header("Heatmap", "Detection density in the image frame", PIXEL_NOTE)
    c1, c2 = st.columns([1, 2])
    subject = c1.radio("Subject", options=["Players", "Ball"], horizontal=True, key=f"ws_heat_subject_{job_id}")
    grid = c2.select_slider(
        "Grid resolution",
        options=["Coarse", "Medium", "Fine"],
        value="Medium",
        key=f"ws_heat_grid_{job_id}",
    )
    bins = {"Coarse": (12, 7), "Medium": (24, 14), "Fine": (40, 23)}[grid]
    positions = build_positions(tracking, kind="players" if subject == "Players" else "ball")
    cells = build_heatmap(positions, width=width, height=height, bins_x=bins[0], bins_y=bins[1])
    if not cells:
        st.info(f"No {subject.lower()} detections are available to build a heatmap.")
        return

    df = pd.DataFrame(cells)
    chart = (
        alt.Chart(df)
        .mark_rect(stroke="#F5F5F1", strokeWidth=0.5)
        .encode(
            x=alt.X("x0:Q", scale=alt.Scale(domain=[0, width], nice=False), title="Image x (px)"),
            x2="x1:Q",
            y=alt.Y("y0:Q", scale=alt.Scale(domain=[0, height], reverse=True, nice=False), title="Image y (px)"),
            y2="y1:Q",
            color=alt.Color("count:Q", scale=alt.Scale(scheme="greens"), title="Detections"),
            tooltip=[alt.Tooltip("count:Q", title="Detections"), "x0:Q", "y0:Q"],
        )
        .properties(height=440)
    )
    st.altair_chart(chart, width="stretch")
    st.caption(
        f"{len(positions)} {subject.lower()} detections binned into a {bins[0]}x{bins[1]} grid. "
        "Camera pans shift the frame, so density reflects screen position rather than pitch zones."
    )


def _render_timeline(job_id: str, tracking: dict, highlights: list[dict], frames: list[int]) -> None:
    keys = _keys(job_id)
    render_section_header("Timeline", "Activity over time", "Click a point to inspect that frame")
    rows = build_timeline(tracking)
    if not rows:
        st.info("No sampled records are available for a timeline.")
        return
    df = pd.DataFrame(rows)

    brush = alt.selection_interval(encodings=["x"], name="brush")
    pick = alt.selection_point(name="pick", fields=["frame"], on="click", nearest=True)

    bands_layer = None
    band_rows = [
        {
            "start": float(h["start_seconds"]),
            "end": float(h["end_seconds"]) if float(h["end_seconds"]) > float(h["start_seconds"]) else float(h["start_seconds"]) + 0.2,
            "label": f"#{h['rank']} Track {h['track_id']}",
            "status": h["review_status"],
        }
        for h in highlights
        if h.get("start_seconds") is not None and h["review_status"] != "dismissed"
    ]
    x_enc = alt.X("timestamp_seconds:Q", title="Time (s)", scale=alt.Scale(domain=brush))
    if band_rows:
        bands_layer = (
            alt.Chart(pd.DataFrame(band_rows))
            .mark_rect(opacity=0.18)
            .encode(
                x=alt.X("start:Q", scale=alt.Scale(domain=brush)),
                x2="end:Q",
                color=alt.Color(
                    "status:N",
                    scale=alt.Scale(domain=list(REVIEW_COLORS.keys()), range=list(REVIEW_COLORS.values())),
                    title="Highlight review",
                ),
                tooltip=["label:N", "status:N", alt.Tooltip("start:Q", format=".1f"), alt.Tooltip("end:Q", format=".1f")],
            )
        )

    activity = (
        alt.Chart(df)
        .mark_line(color="#1E6B4B", strokeWidth=1.8, point=alt.OverlayMarkDef(size=26, color="#1E6B4B"))
        .encode(
            x=x_enc,
            y=alt.Y("activity_pixels:Q", title="Player image activity (px)"),
            tooltip=[
                alt.Tooltip("timestamp_seconds:Q", title="Time (s)", format=".2f"),
                "frame:Q",
                alt.Tooltip("activity_pixels:Q", format=".0f"),
                "players_visible:Q",
                "ball_detections:Q",
            ],
        )
        .add_params(pick)
    )
    top = (alt.layer(bands_layer, activity) if bands_layer is not None else activity).properties(height=240)

    players_line = (
        alt.Chart(df)
        .mark_area(color="#7A8B83", opacity=0.35, line={"color": "#161B18", "strokeWidth": 1})
        .encode(
            x=alt.X("timestamp_seconds:Q", title="Time (s) — drag to zoom the chart above"),
            y=alt.Y("players_visible:Q", title="Players visible"),
        )
    )
    ball_ticks = (
        alt.Chart(df[df["ball_visible"]])
        .mark_tick(color="#B07D3C", thickness=2, size=14)
        .encode(x="timestamp_seconds:Q", y=alt.value(4), tooltip=[alt.Tooltip("timestamp_seconds:Q", title="Ball seen (s)")])
    )
    bottom = alt.layer(players_line, ball_ticks).add_params(brush).properties(height=110)

    event = st.altair_chart(
        alt.vconcat(top, bottom).resolve_scale(color="independent"),
        width="stretch",
        on_select="rerun",
        selection_mode="pick",
        key=f"ws_timeline_chart_{job_id}",
    )

    picked = None
    try:
        selection = event.selection.get("pick") if event is not None else None
        if selection:
            picked = int(selection[0]["frame"])
    except (AttributeError, KeyError, TypeError, ValueError):
        picked = None
    if picked is not None and st.session_state.get(keys["timeline_pick"]) != picked:
        st.session_state[keys["timeline_pick"]] = picked
        _queue_jump(job_id, frames, picked)
        st.rerun()

    c1, c2, c3 = st.columns(3)
    c1.metric("Sampled records", len(rows))
    c2.metric("Records with ball", int(df["ball_visible"].sum()))
    c3.metric("Peak activity", f"{df['activity_pixels'].max():.0f} px at {df.loc[df['activity_pixels'].idxmax(), 'timestamp_seconds']:.1f}s")
    st.caption("Shaded bands mark candidate highlight windows (dismissed ones hidden). Ball ticks show sampled ball detections.")


def _review_callback(job: dict, highlight_id: str, status: str, note_key: str) -> None:
    repo, artifacts, _ = get_services()
    note = st.session_state.get(note_key)
    try:
        HighlightReviewService(repo, artifacts).set_review(job, highlight_id, review_status=status, review_note=note)
        st.session_state["ws_review_flash"] = f"Highlight marked {status.replace('_', ' ')}."
    except PitchLineError as exc:
        st.session_state["ws_review_flash"] = f"Review update failed: {exc.to_user_message()}"


def _render_highlight_review(job: dict, tracking: dict, highlights: list[dict], frames: list[int]) -> None:
    job_id = job["id"]
    render_section_header(
        "Highlight review",
        "Candidate highlights (manual review required)",
        "Movement-based suggestions, not detected goals, shots, or fouls",
    )
    flash = st.session_state.pop("ws_review_flash", None)
    if flash:
        st.toast(flash)
    if not highlights:
        st.info("No candidate highlights were generated for this job.")
        return

    counts = {s: sum(1 for h in highlights if h["review_status"] == s) for s in REVIEW_COLORS}
    c1, c2, c3 = st.columns(3)
    c1.metric("Pending review", counts["pending_review"])
    c2.metric("Approved", counts["approved"])
    c3.metric("Dismissed", counts["dismissed"])

    source = Path(job["input_video_path"])
    for h in highlights:
        with st.container(border=True):
            info, thumb = st.columns([3, 2])
            with info:
                st.markdown(
                    f"**#{h['rank']} · Track {h['track_id']}** {status_badge_html(h['review_status'])}",
                    unsafe_allow_html=True,
                )
                st.caption(
                    f"Window {_fmt_ts(h.get('start_seconds'))} – {_fmt_ts(h.get('end_seconds'))} · "
                    f"Peak frame {h.get('peak_frame', '--')} · "
                    f"Window movement {h.get('window_movement_pixels') or 0:.0f} px · "
                    f"Total movement {h['movement_pixels']:.0f} px"
                )
                st.caption(h["reason"])
                note_key = f"ws_note_{h['id']}"
                if note_key not in st.session_state:
                    st.session_state[note_key] = h.get("review_note") or ""
                st.text_input("Reviewer note", key=note_key, placeholder="Optional context for this decision")

                b1, b2, b3, b4 = st.columns(4)
                b1.button(
                    "Approve",
                    key=f"ws_appr_{h['id']}",
                    type="primary" if h["review_status"] != "approved" else "secondary",
                    on_click=_review_callback,
                    args=(job, h["id"], "approved", note_key),
                    width="stretch",
                )
                b2.button(
                    "Dismiss",
                    key=f"ws_dism_{h['id']}",
                    on_click=_review_callback,
                    args=(job, h["id"], "dismissed", note_key),
                    width="stretch",
                )
                b3.button(
                    "Reset",
                    key=f"ws_reset_{h['id']}",
                    on_click=_review_callback,
                    args=(job, h["id"], "pending_review", note_key),
                    disabled=h["review_status"] == "pending_review",
                    width="stretch",
                )
                b4.button(
                    "Inspect frames",
                    key=f"ws_insp_{h['id']}",
                    on_click=_queue_jump,
                    args=(job_id, frames, int(h.get("peak_frame") or h.get("start_frame") or 0)),
                    kwargs={"focus": int(h["track_id"]), "clip": h["id"]},
                    width="stretch",
                )
                if h.get("reviewed_at"):
                    st.caption(f"Reviewed at {str(h['reviewed_at'])[:19].replace('T', ' ')} UTC")
            with thumb:
                peak = h.get("peak_frame")
                if peak is not None and source.exists():
                    try:
                        frame = _get_frame(source, int(peak))
                        st.image(
                            annotate_frame(frame, find_record(tracking, int(peak)), focus_track_id=int(h["track_id"])),
                            caption=f"Peak frame {peak} ({_fmt_ts(int(peak) / max(get_video_dimensions(tracking)[2], 1.0))})",
                            width="stretch",
                        )
                    except PitchLineError as exc:
                        st.caption(exc.to_user_message())
                else:
                    st.caption("Peak frame unavailable for this highlight.")


def _render_frame_inspector(job: dict, tracking: dict, highlights: list[dict], frames: list[int]) -> None:
    job_id = job["id"]
    keys = _keys(job_id)
    render_section_header("Frame inspector", "Sampled frame and clip inspection", "Boxes drawn from persisted tracking records")
    source = Path(job["input_video_path"])
    if not frames:
        st.info("No sampled frames are available for inspection.")
        return
    if not source.exists():
        st.warning(f"Source video is no longer available at {source}; frame inspection needs the original file.")
        return

    _, _, fps = get_video_dimensions(tracking)
    st.session_state.setdefault(keys["frame_idx"], 0)
    st.session_state[keys["frame_idx"]] = min(max(0, int(st.session_state[keys["frame_idx"]])), len(frames) - 1)

    def _step(delta: int) -> None:
        st.session_state[keys["frame_idx"]] = min(max(0, int(st.session_state[keys["frame_idx"]]) + delta), len(frames) - 1)

    nav1, nav2, nav3 = st.columns([1, 6, 1])
    nav1.button("Previous", key=f"ws_prev_{job_id}", on_click=_step, args=(-1,), width="stretch")
    nav3.button("Next", key=f"ws_next_{job_id}", on_click=_step, args=(1,), width="stretch")
    with nav2:
        if len(frames) > 1:
            st.slider(
                "Sampled frame position",
                min_value=0,
                max_value=len(frames) - 1,
                key=keys["frame_idx"],
                help="Only frames where detection ran are available.",
            )
    idx = int(st.session_state[keys["frame_idx"]])
    frame_index = frames[idx]
    record = find_record(tracking, frame_index) or {}

    present_tracks = sorted(int(p["track_id"]) for p in record.get("players") or [])
    focus_options: list[int | None] = [None, *present_tracks]
    current_focus = st.session_state.get(keys["focus"])
    if current_focus not in focus_options:
        focus_options.append(current_focus)
    st.session_state.setdefault(keys["focus"], None)

    left, right = st.columns([3, 1])
    with right:
        st.selectbox(
            "Highlight track",
            options=focus_options,
            format_func=lambda t: "None" if t is None else f"Track #{t}",
            key=keys["focus"],
        )
        st.metric("Frame", f"{frame_index}")
        st.metric("Timestamp", _fmt_ts(frame_index / fps if fps else None))
        st.metric("Players / ball", f"{len(record.get('players') or [])} / {len(record.get('ball') or [])}")
    with left:
        try:
            frame = _get_frame(source, frame_index)
            st.image(
                annotate_frame(frame, record, focus_track_id=st.session_state.get(keys["focus"])),
                caption=f"Sampled frame {idx + 1} of {len(frames)}",
                width="stretch",
            )
        except PitchLineError as exc:
            st.error(exc.to_user_message())

    with st.expander("Detections in this frame", expanded=False):
        detail = [
            {"type": "player", **{k: (round(v, 1) if isinstance(v, float) else v) for k, v in p.items()}}
            for p in record.get("players") or []
        ] + [
            {"type": "ball", **{k: (round(v, 1) if isinstance(v, float) else v) for k, v in b.items()}}
            for b in record.get("ball") or []
        ]
        if detail:
            st.dataframe(detail, width="stretch", hide_index=True)
        else:
            st.caption("No tracked detections in this sampled frame.")

    render_section_header("Clip", "Highlight clip inspection", "Plays the original footage for the selected window")
    timed = [h for h in highlights if h.get("start_seconds") is not None]
    clip_options: list[str | None] = [None, *[h["id"] for h in timed]]
    if st.session_state.get(keys["clip"]) not in clip_options:
        st.session_state[keys["clip"]] = None
    lookup = {h["id"]: h for h in timed}
    clip_id = st.selectbox(
        "Clip window",
        options=clip_options,
        format_func=lambda cid: "None" if cid is None else (
            f"#{lookup[cid]['rank']} Track {lookup[cid]['track_id']} "
            f"({_fmt_ts(lookup[cid]['start_seconds'])} – {_fmt_ts(lookup[cid]['end_seconds'])})"
        ),
        key=keys["clip"],
    )
    if clip_id is None:
        st.caption("Choose a candidate highlight window, or use Inspect frames from Highlight review.")
        return

    h = lookup[clip_id]
    start_sec = int(max(0.0, float(h["start_seconds"]) - 0.5))
    end_sec = max(start_sec + 1, int(np.ceil(float(h["end_seconds"]) + 0.5)))
    st.video(str(source), start_time=start_sec, end_time=end_sec)
    strip = frames_in_window(tracking, int(h["start_frame"]), int(h["end_frame"]), limit=6)
    if strip:
        cols = st.columns(len(strip))
        for col, f in zip(cols, strip):
            try:
                img = annotate_frame(_get_frame(source, f), find_record(tracking, f), focus_track_id=int(h["track_id"]))
                col.image(img, caption=f"{_fmt_ts(f / fps if fps else None)} · f{f}", width="stretch")
            except PitchLineError as exc:
                col.caption(exc.to_user_message())


# ----------------------------------------------------------------------
# Non-completed jobs (stale-result guard)
# ----------------------------------------------------------------------
def _render_non_completed_notice(job: dict, prev_ok: dict | None) -> None:
    status = job["status"]
    banner_class = "pl-banner-err" if status == "failed" else "pl-banner-warn"
    st.markdown(
        f"""
        <div class="pl-banner {banner_class}">
            {status_badge_html(status)}
            <strong>No results available for this job ({html.escape(job['id'])}).</strong>
            <br/>{html.escape(job.get('error_message') or f'Job status is {status}.')}
        </div>
        """,
        unsafe_allow_html=True,
    )
    c1, c2 = st.columns(2)
    if c1.button("Open processing monitor", width="stretch", key=f"ws_mon_{job['id']}"):
        navigate_to("processing", job_id=job["id"])
    if c2.button("Start new analysis", width="stretch", key=f"ws_new_{job['id']}"):
        navigate_to("new_analysis")

    if prev_ok is not None:
        render_section_header("Previous result available", "Last completed analysis (separate job)", "Explicitly separated from the selected job")
        st.markdown(
            f"""
            <div class="pl-banner">
                {status_badge_html('previous')}
                <strong>Previous successful job:</strong>
                {html.escape(prev_ok.get('match_title') or prev_ok['id'])}
                (<code>{html.escape(prev_ok['id'])}</code> · {html.escape(prev_ok.get('video_filename') or '')})
                <br/>Old metrics and analytics are not displayed as results for the current job.
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Switch to previous successful job", key=f"ws_prev_job_{job['id']}"):
            navigate_to("workspace", job_id=prev_ok["id"])


# ----------------------------------------------------------------------
# Page entrypoint
# ----------------------------------------------------------------------
def render() -> None:
    repo, artifacts, manager = get_services()

    render_brand_header("Analysis workspace · tracking analytics, highlight review, and frame inspection")
    job_id = render_job_selector(manager, key="ws_job_selector")
    if job_id is None:
        job_id = get_selected_job_id(manager)
    if job_id is None:
        st.info("No analysis jobs recorded yet. Run an analysis first.")
        if st.button("New analysis", type="primary"):
            navigate_to("new_analysis")
        return

    view = manager.get_job_view(job_id)
    if view is None:
        st.warning("Selected job was not found.")
        return

    job = view["job"]
    result = view["result"]
    st.markdown(
        f"""
        <div class="pl-card">
            <h3>{html.escape(job.get('match_title') or job['id'])} {status_badge_html(job['status'])}</h3>
            <p>
                <strong>Project:</strong> {html.escape(job.get('project_name') or 'Local Matches')} ·
                <strong>Job ID:</strong> <code>{html.escape(job['id'])}</code> ·
                <strong>Profile:</strong> {html.escape(job.get('profile_name') or 'custom')} ·
                <strong>Elapsed:</strong> {format_duration(job.get('elapsed_seconds'))}
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if job["status"] != "completed" or result is None:
        _render_non_completed_notice(job, view["previous_successful_job"])
        return

    tracking_path = Path(job["tracking_output_path"])
    tracking: dict | None = None
    if tracking_path.exists():
        try:
            tracking = _cached_tracking(str(tracking_path), tracking_path.stat().st_mtime)
        except PitchLineError as exc:
            st.error(exc.to_user_message())

    highlights = view["highlights"]
    if tracking is not None:
        highlights = HighlightReviewService(repo, artifacts).ensure_timing(job_id, tracking)
    frames = sampled_frames(tracking) if tracking else []

    keys = _keys(job_id)
    _apply_pending(job_id)
    st.session_state.setdefault(keys["section"], "Overview")
    section = st.segmented_control(
        "Workspace section",
        options=SECTIONS,
        required=True,
        key=keys["section"],
        label_visibility="collapsed",
    ) or "Overview"

    if section == "Overview":
        _render_overview(job, result, view["report"], view["artifacts"])
        return
    if tracking is None:
        st.warning(f"Tracking artifact is missing at {tracking_path}; analytics need the persisted tracking.json.")
        return
    if section == "Trajectories":
        _render_trajectories(job_id, tracking)
    elif section == "Heatmap":
        _render_heatmap(job_id, tracking)
    elif section == "Timeline":
        _render_timeline(job_id, tracking, highlights, frames)
    elif section == "Highlight review":
        _render_highlight_review(job, tracking, highlights, frames)
    elif section == "Frame inspector":
        _render_frame_inspector(job, tracking, highlights, frames)
