"""Visual analytics derived from persisted PitchLine tracking data.

Pure computation helpers (no Streamlit imports) so they can be unit tested and
reused by the UI, CLI, or future exporters. All positions are image pixels.
"""

from __future__ import annotations

import json
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from pitchline.exceptions import StorageError, VideoDecodeError

# Colours (BGR for OpenCV drawing) aligned with the tactics-room palette.
_COLOR_FOCUS = (75, 107, 30)      # #1E6B4B pitch green
_COLOR_PLAYER = (150, 150, 150)   # neutral grey
_COLOR_BALL = (25, 138, 214)      # amber


def load_tracking_file(path: str | Path) -> dict[str, Any]:
    """Load a tracking JSON artifact for analytics."""
    target = Path(path)
    if not target.exists():
        raise StorageError(
            f"Tracking artifact not found: {target}",
            hint="The job folder may have been moved or cleaned up.",
        )
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StorageError(f"Failed to read tracking artifact '{target}': {exc}") from exc
    if not isinstance(data, dict):
        raise StorageError(f"Tracking artifact '{target}' must contain a JSON object.")
    return data


def get_video_dimensions(tracking: dict[str, Any]) -> tuple[int, int, float]:
    """Return (width, height, fps) from versioned or legacy tracking payloads."""
    source = tracking.get("source_video") if isinstance(tracking.get("source_video"), dict) else {}
    width = int(source.get("width") or tracking.get("width") or 0)
    height = int(source.get("height") or tracking.get("height") or 0)
    fps = float(source.get("fps") or tracking.get("fps") or 0.0)
    return width, height, fps


def _center(item: dict[str, Any]) -> tuple[float, float]:
    return (
        float(item["x"]) + float(item["width"]) / 2.0,
        float(item["y"]) + float(item["height"]) / 2.0,
    )


def build_positions(tracking: dict[str, Any], *, kind: str = "players") -> list[dict[str, Any]]:
    """Flatten sampled records into rows of box-centre positions.

    kind: "players" or "ball".
    """
    key = "players" if kind == "players" else "ball"
    rows: list[dict[str, Any]] = []
    for record in tracking.get("records") or []:
        frame = int(record.get("frame", 0))
        ts = float(record.get("timestamp_seconds", 0.0))
        for item in record.get(key) or []:
            cx, cy = _center(item)
            rows.append(
                {
                    "frame": frame,
                    "timestamp_seconds": ts,
                    "track_id": int(item["track_id"]),
                    "x": round(cx, 2),
                    "y": round(cy, 2),
                    "confidence": round(float(item["confidence"]), 3),
                }
            )
    return rows


def rank_tracks_by_movement(tracking: dict[str, Any]) -> list[dict[str, Any]]:
    """Rank player tracks by cumulative centre movement (same definition as metrics)."""
    stats: dict[int, dict[str, Any]] = defaultdict(lambda: {"samples": 0, "movement": 0.0, "last": None})
    for row in build_positions(tracking, kind="players"):
        entry = stats[row["track_id"]]
        entry["samples"] += 1
        if entry["last"] is not None:
            lx, ly = entry["last"]
            entry["movement"] += ((row["x"] - lx) ** 2 + (row["y"] - ly) ** 2) ** 0.5
        entry["last"] = (row["x"], row["y"])
    ranked = [
        {"track_id": tid, "visible_samples": s["samples"], "movement_pixels": round(s["movement"], 2)}
        for tid, s in stats.items()
    ]
    ranked.sort(key=lambda r: r["movement_pixels"], reverse=True)
    return ranked


def build_heatmap(
    positions: list[dict[str, Any]],
    *,
    width: int,
    height: int,
    bins_x: int = 24,
    bins_y: int = 14,
) -> list[dict[str, Any]]:
    """Bin positions into a grid over the image frame and return non-empty cells."""
    if width <= 0 or height <= 0 or bins_x < 1 or bins_y < 1:
        return []
    counts = np.zeros((bins_y, bins_x), dtype=int)
    cell_w = width / bins_x
    cell_h = height / bins_y
    for row in positions:
        bx = min(bins_x - 1, max(0, int(row["x"] // cell_w)))
        by = min(bins_y - 1, max(0, int(row["y"] // cell_h)))
        counts[by, bx] += 1

    cells: list[dict[str, Any]] = []
    for by in range(bins_y):
        for bx in range(bins_x):
            if counts[by, bx] == 0:
                continue
            cells.append(
                {
                    "x0": round(bx * cell_w, 1),
                    "x1": round((bx + 1) * cell_w, 1),
                    "y0": round(by * cell_h, 1),
                    "y1": round((by + 1) * cell_h, 1),
                    "count": int(counts[by, bx]),
                }
            )
    return cells


def build_timeline(tracking: dict[str, Any]) -> list[dict[str, Any]]:
    """Per-sample timeline: visible players, ball presence, and player image activity.

    activity_pixels = summed centre displacement of tracks present in both this
    sample and the previous sample (image pixels, not metres).
    """
    rows: list[dict[str, Any]] = []
    previous: dict[int, tuple[float, float]] = {}
    for record in tracking.get("records") or []:
        current: dict[int, tuple[float, float]] = {}
        confidences: list[float] = []
        for item in record.get("players") or []:
            current[int(item["track_id"])] = _center(item)
            confidences.append(float(item["confidence"]))
        activity = 0.0
        for tid, (cx, cy) in current.items():
            if tid in previous:
                px, py = previous[tid]
                activity += ((cx - px) ** 2 + (cy - py) ** 2) ** 0.5
        balls = record.get("ball") or []
        rows.append(
            {
                "frame": int(record.get("frame", 0)),
                "timestamp_seconds": float(record.get("timestamp_seconds", 0.0)),
                "players_visible": len(current),
                "ball_detections": len(balls),
                "ball_visible": bool(balls),
                "mean_player_confidence": round(sum(confidences) / len(confidences), 3) if confidences else 0.0,
                "activity_pixels": round(activity, 2),
            }
        )
        previous = current
    return rows


def compute_highlight_window(
    tracking: dict[str, Any],
    track_id: int,
    *,
    window_seconds: float = 3.0,
) -> dict[str, Any] | None:
    """Find the time window where a track moved the most (image pixels).

    Returns start/end seconds and frames plus the sampled frame with the largest
    single-step displacement (peak_frame). Returns None if the track has no samples.
    """
    samples = [row for row in build_positions(tracking, kind="players") if row["track_id"] == int(track_id)]
    if not samples:
        return None
    if len(samples) == 1:
        only = samples[0]
        return {
            "start_seconds": only["timestamp_seconds"],
            "end_seconds": only["timestamp_seconds"],
            "start_frame": only["frame"],
            "end_frame": only["frame"],
            "peak_frame": only["frame"],
            "window_movement_pixels": 0.0,
        }

    steps: list[tuple[float, int, float]] = []  # (timestamp of step end, frame, displacement)
    for prev, cur in zip(samples, samples[1:]):
        dist = ((cur["x"] - prev["x"]) ** 2 + (cur["y"] - prev["y"]) ** 2) ** 0.5
        steps.append((cur["timestamp_seconds"], cur["frame"], dist))

    best_sum = -1.0
    best_range = (0, 0)
    left = 0
    running = 0.0
    for right in range(len(steps)):
        running += steps[right][2]
        while steps[right][0] - steps[left][0] > window_seconds and left < right:
            running -= steps[left][2]
            left += 1
        if running > best_sum:
            best_sum = running
            best_range = (left, right)

    lo, hi = best_range
    # Window starts at the sample preceding the first step in the range.
    start_sample = samples[lo]
    end_sample = samples[hi + 1]
    peak = max(steps[lo : hi + 1], key=lambda s: s[2])
    return {
        "start_seconds": round(start_sample["timestamp_seconds"], 3),
        "end_seconds": round(end_sample["timestamp_seconds"], 3),
        "start_frame": int(start_sample["frame"]),
        "end_frame": int(end_sample["frame"]),
        "peak_frame": int(peak[1]),
        "window_movement_pixels": round(best_sum, 2),
    }


def sampled_frames(tracking: dict[str, Any]) -> list[int]:
    """Return sorted sampled frame indices present in the tracking records."""
    return sorted(int(r.get("frame", 0)) for r in tracking.get("records") or [])


def find_record(tracking: dict[str, Any], frame_index: int) -> dict[str, Any] | None:
    """Return the sampled record at or nearest to frame_index."""
    records = tracking.get("records") or []
    if not records:
        return None
    frames = [int(r.get("frame", 0)) for r in records]
    pos = bisect_left(frames, int(frame_index))
    if pos < len(frames) and frames[pos] == frame_index:
        return records[pos]
    candidates = [i for i in (pos - 1, pos) if 0 <= i < len(frames)]
    best = min(candidates, key=lambda i: abs(frames[i] - frame_index))
    return records[best]


def frames_in_window(tracking: dict[str, Any], start_frame: int, end_frame: int, *, limit: int = 6) -> list[int]:
    """Pick up to `limit` evenly spaced sampled frames within [start_frame, end_frame]."""
    inside = [f for f in sampled_frames(tracking) if start_frame <= f <= end_frame]
    if len(inside) <= limit:
        return inside
    idx = np.linspace(0, len(inside) - 1, limit).round().astype(int)
    return [inside[i] for i in sorted(set(idx.tolist()))]


def read_video_frame(video_path: str | Path, frame_index: int) -> np.ndarray:
    """Decode a single frame (RGB) from a local video using OpenCV."""
    import cv2

    path = Path(video_path)
    if not path.exists():
        raise VideoDecodeError(
            f"Video file not found for frame inspection: {path}",
            hint="The source video may have been moved or deleted.",
        )
    capture = cv2.VideoCapture(str(path))
    try:
        if not capture.isOpened():
            raise VideoDecodeError(f"OpenCV could not open video '{path}'.")
        capture.set(cv2.CAP_PROP_POS_FRAMES, int(frame_index))
        ok, frame = capture.read()
        if not ok or frame is None:
            raise VideoDecodeError(
                f"Could not decode frame {frame_index} from '{path}'.",
                hint="The frame index may be beyond the end of the video.",
            )
        return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    finally:
        capture.release()


def annotate_frame(
    frame_rgb: np.ndarray,
    record: dict[str, Any] | None,
    *,
    focus_track_id: int | None = None,
) -> np.ndarray:
    """Draw tracked boxes from a sampled record onto an RGB frame copy."""
    import cv2

    canvas = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)
    if record:
        for item in record.get("players") or []:
            tid = int(item["track_id"])
            is_focus = focus_track_id is not None and tid == int(focus_track_id)
            color = _COLOR_FOCUS if is_focus else _COLOR_PLAYER
            thickness = 3 if is_focus else 1
            x0, y0 = int(item["x"]), int(item["y"])
            x1, y1 = int(item["x"] + item["width"]), int(item["y"] + item["height"])
            cv2.rectangle(canvas, (x0, y0), (x1, y1), color, thickness)
            cv2.putText(
                canvas,
                f"#{tid}",
                (x0, max(12, y0 - 4)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                color,
                1,
                cv2.LINE_AA,
            )
        for item in record.get("ball") or []:
            cx, cy = _center(item)
            radius = max(6, int(max(item["width"], item["height"]) / 2) + 4)
            cv2.circle(canvas, (int(cx), int(cy)), radius, _COLOR_BALL, 2)
    return cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)


def _track_quality(samples: int, avg_conf: float) -> str:
    if samples >= 10 and avg_conf >= 0.65:
        return "high"
    if samples >= 3 and avg_conf >= 0.45:
        return "medium"
    return "low"


def build_track_explorer(
    tracking: dict[str, Any],
    highlights: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Build detailed visual-track explorer rows (all distances in image pixels)."""
    _, _, fps = get_video_dimensions(tracking)
    interval = int(tracking.get("detection_interval") or 1)
    by_track_hl: dict[int, list[str]] = defaultdict(list)
    for h in highlights or []:
        by_track_hl[int(h["track_id"])].append(str(h["id"]))

    stats: dict[int, dict[str, Any]] = defaultdict(
        lambda: {
            "samples": 0,
            "movement": 0.0,
            "conf_sum": 0.0,
            "first_ts": None,
            "last_ts": None,
            "last_pos": None,
            "timestamps": [],
        }
    )
    for row in build_positions(tracking, kind="players"):
        tid = row["track_id"]
        entry = stats[tid]
        entry["samples"] += 1
        entry["conf_sum"] += row["confidence"]
        ts = row["timestamp_seconds"]
        if entry["first_ts"] is None or ts < entry["first_ts"]:
            entry["first_ts"] = ts
        if entry["last_ts"] is None or ts > entry["last_ts"]:
            entry["last_ts"] = ts
        entry["timestamps"].append(ts)
        if entry["last_pos"] is not None:
            lx, ly = entry["last_pos"]
            entry["movement"] += ((row["x"] - lx) ** 2 + (row["y"] - ly) ** 2) ** 0.5
        entry["last_pos"] = (row["x"], row["y"])

    rows: list[dict[str, Any]] = []
    for tid, s in stats.items():
        samples = s["samples"]
        avg_conf = round(s["conf_sum"] / samples, 3)
        vis_sec = round(samples * interval / fps, 2) if fps > 0 else 0.0
        rows.append(
            {
                "track_id": tid,
                "visible_samples": samples,
                "visible_seconds_estimate": vis_sec,
                "movement_pixels": round(s["movement"], 2),
                "average_confidence": avg_conf,
                "first_seen_seconds": round(float(s["first_ts"] or 0.0), 3),
                "last_seen_seconds": round(float(s["last_ts"] or 0.0), 3),
                "quality": _track_quality(samples, avg_conf),
                "related_candidate_ids": by_track_hl.get(tid, []),
                "timestamps": s["timestamps"][:40],
            }
        )
    rows.sort(key=lambda r: r["movement_pixels"], reverse=True)
    return rows


def _group_contiguous_intervals(
    records: list[dict[str, Any]],
    predicate: Any,
) -> list[dict[str, Any]]:
    intervals: list[dict[str, Any]] = []
    start_rec: dict[str, Any] | None = None
    prev_rec: dict[str, Any] | None = None
    count = 0
    for rec in records:
        if predicate(rec):
            if start_rec is None:
                start_rec = rec
                count = 1
            else:
                count += 1
            prev_rec = rec
        elif start_rec is not None and prev_rec is not None:
            intervals.append(
                {
                    "start_seconds": float(start_rec.get("timestamp_seconds", 0.0)),
                    "end_seconds": float(prev_rec.get("timestamp_seconds", 0.0)),
                    "start_frame": int(start_rec.get("frame", 0)),
                    "end_frame": int(prev_rec.get("frame", 0)),
                    "sample_count": count,
                }
            )
            start_rec = None
            prev_rec = None
            count = 0
    if start_rec is not None and prev_rec is not None:
        intervals.append(
            {
                "start_seconds": float(start_rec.get("timestamp_seconds", 0.0)),
                "end_seconds": float(prev_rec.get("timestamp_seconds", 0.0)),
                "start_frame": int(start_rec.get("frame", 0)),
                "end_frame": int(prev_rec.get("frame", 0)),
                "sample_count": count,
            }
        )
    return intervals


def build_ball_summary(tracking: dict[str, Any], metrics: dict[str, Any]) -> dict[str, Any]:
    """Build ball detection visibility, confidence timeline, and missing-detection intervals."""
    records = tracking.get("records") or []
    core = metrics.get("metrics") if isinstance(metrics.get("metrics"), dict) else metrics
    timeline: list[dict[str, Any]] = []
    for rec in records:
        balls = rec.get("ball") or []
        avg_conf = round(sum(float(b["confidence"]) for b in balls) / len(balls), 3) if balls else None
        timeline.append(
            {
                "frame": int(rec.get("frame", 0)),
                "timestamp_seconds": float(rec.get("timestamp_seconds", 0.0)),
                "detections": len(balls),
                "visible": bool(balls),
                "confidence": avg_conf,
            }
        )

    visible_intervals = _group_contiguous_intervals(records, lambda r: bool(r.get("ball")))
    missing_intervals = _group_contiguous_intervals(records, lambda r: not bool(r.get("ball")))
    return {
        "ball_detections": int(core.get("ball_detections", 0)),
        "ball_visibility_percent": float(core.get("ball_visibility_percent", 0.0)),
        "ball_average_confidence": float(core.get("ball_average_confidence", 0.0)),
        "timeline": timeline,
        "visible_intervals": visible_intervals,
        "missing_intervals": missing_intervals,
        "limitations": [
            "Ball detection visibility shows where COCO sports-ball detections survived confidence and ByteTrack filters, not proof that the ball was physically absent.",
            "Small, blurred, or occluded balls are frequently missed by generic COCO weights.",
        ],
    }


def build_evidence_events(
    tracking: dict[str, Any],
    metrics: dict[str, Any],
    highlights: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Derive strictly evidence-based events from tracking, metrics, and candidate highlights."""
    records = tracking.get("records") or []
    events: list[dict[str, Any]] = []
    seen_tracks: set[int] = set()
    active_tracks: set[int] = set()
    prev_ball: bool | None = None
    prev_conf: float | None = None
    idx = 0

    def _add(
        *,
        ts: float,
        frame: int,
        ev_type: str,
        source: str,
        status: str,
        description: str,
        confidence: float | None = None,
        track_ids: list[int] | None = None,
        evidence: dict[str, Any] | None = None,
    ) -> None:
        nonlocal idx
        idx += 1
        events.append(
            {
                "id": f"ev-{idx}",
                "timestamp_seconds": round(float(ts), 3),
                "frame": int(frame),
                "type": ev_type,
                "source": source,
                "confidence": round(float(confidence), 3) if confidence is not None else None,
                "status": status,
                "description": description,
                "track_ids": track_ids or [],
                "evidence": evidence or {},
            }
        )

    for rec in records:
        frame = int(rec.get("frame", 0))
        ts = float(rec.get("timestamp_seconds", 0.0))
        balls = rec.get("ball") or []
        has_ball = bool(balls)
        if has_ball and prev_ball is not True:
            bconf = max(float(b["confidence"]) for b in balls)
            _add(
                ts=ts,
                frame=frame,
                ev_type="ball_detected",
                source="yolo_coco_sports_ball + ByteTrack",
                status="measured",
                confidence=bconf,
                description=f"Ball detection visibility started ({len(balls)} detection).",
                evidence={"detections": len(balls), "confidence": round(bconf, 3)},
            )
        elif not has_ball and prev_ball is True:
            _add(
                ts=ts,
                frame=frame,
                ev_type="ball_not_detected",
                source="yolo_coco_sports_ball + ByteTrack",
                status="measured",
                description="Surviving ball detections stopped (does not prove ball absence).",
                evidence={"frame": frame},
            )
        prev_ball = has_ball

        players = rec.get("players") or []
        current_ids = {int(p["track_id"]) for p in players}
        for tid in sorted(current_ids - active_tracks):
            pconf = next((float(p["confidence"]) for p in players if int(p["track_id"]) == tid), None)
            if tid not in seen_tracks:
                seen_tracks.add(tid)
                _add(
                    ts=ts,
                    frame=frame,
                    ev_type="visual_track_created",
                    source="ByteTrack person tracker",
                    status="measured",
                    confidence=pconf,
                    track_ids=[tid],
                    description=f"Visual track #{tid} first appeared.",
                    evidence={"track_id": tid},
                )
        for tid in sorted(active_tracks - current_ids):
            _add(
                ts=ts,
                frame=frame,
                ev_type="visual_track_lost",
                source="ByteTrack person tracker",
                status="measured",
                track_ids=[tid],
                description=f"Visual track #{tid} dropped from sampled detections.",
                evidence={"track_id": tid},
            )
        active_tracks = current_ids

        if players:
            mean_conf = sum(float(p["confidence"]) for p in players) / len(players)
            if prev_conf is not None and (prev_conf - mean_conf) >= 0.12:
                _add(
                    ts=ts,
                    frame=frame,
                    ev_type="confidence_drop",
                    source="sample_mean_confidence",
                    status="derived",
                    confidence=mean_conf,
                    description=f"Mean player detection confidence dropped from {prev_conf:.2f} to {mean_conf:.2f}.",
                    evidence={"previous_confidence": round(prev_conf, 3), "current_confidence": round(mean_conf, 3)},
                )
            prev_conf = mean_conf

    for h in highlights or []:
        _add(
            ts=float(h.get("start_seconds") or 0.0),
            frame=int(h.get("peak_frame") or h.get("start_frame") or 0),
            ev_type="high_movement",
            source="highlights_and_report_agent",
            status="requires_review" if h.get("review_status") == "pending_review" else "suggested",
            track_ids=[int(h["track_id"])],
            description=(
                f"Candidate movement moment for visual track #{h['track_id']} "
                f"({h['movement_pixels']} image px)."
            ),
            evidence={
                "candidate_id": h["id"],
                "movement_pixels": h["movement_pixels"],
                "review_status": h.get("review_status"),
            },
        )

    for warning in metrics.get("warnings") or []:
        _add(
            ts=0.0,
            frame=0,
            ev_type="quality_warning",
            source="metrics_engine",
            status="derived",
            description=str(warning),
            evidence={"warning": warning},
        )

    events.sort(key=lambda e: (e["timestamp_seconds"], e["frame"]))
    return events


def build_timeline_markers(
    tracking: dict[str, Any],
    metrics: dict[str, Any],
    highlights: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Build clickable timeline markers combining ball intervals, candidates, and quality events."""
    markers: list[dict[str, Any]] = []
    idx = 0
    for iv in _group_contiguous_intervals(tracking.get("records") or [], lambda r: bool(r.get("ball"))):
        idx += 1
        markers.append(
            {
                "id": f"mk-ball-{idx}",
                "timestamp_seconds": iv["start_seconds"],
                "end_seconds": iv["end_seconds"],
                "type": "ball_visible_interval",
                "label": f"Ball visible ({iv['sample_count']} samples)",
                "source": "tracking",
                "confidence": None,
                "status": "measured",
                "review_status": None,
                "evidence": iv,
            }
        )

    for h in highlights or []:
        ts = float(h.get("start_seconds") or 0.0)
        end = float(h.get("end_seconds") or ts)
        markers.append(
            {
                "id": f"mk-hl-{h['id']}",
                "timestamp_seconds": ts,
                "end_seconds": end,
                "type": "candidate_movement_moment",
                "label": h.get("title") or f"Candidate #{h['rank']} (Track #{h['track_id']})",
                "source": "highlights_and_report_agent",
                "confidence": None,
                "status": "requires_review" if h.get("review_status") == "pending_review" else "suggested",
                "review_status": h.get("review_status"),
                "evidence": {
                    "candidate_id": h["id"],
                    "track_id": h["track_id"],
                    "movement_pixels": h["movement_pixels"],
                    "window_movement_pixels": h.get("window_movement_pixels"),
                },
            }
        )

    for ev in build_evidence_events(tracking, metrics, highlights):
        if ev["type"] in {"ball_not_detected", "confidence_drop", "visual_track_created", "visual_track_lost"}:
            markers.append(
                {
                    "id": f"mk-{ev['id']}",
                    "timestamp_seconds": ev["timestamp_seconds"],
                    "end_seconds": ev["timestamp_seconds"],
                    "type": ev["type"],
                    "label": ev["description"],
                    "source": ev["source"],
                    "confidence": ev["confidence"],
                    "status": ev["status"],
                    "review_status": None,
                    "evidence": ev["evidence"],
                }
            )

    markers.sort(key=lambda m: m["timestamp_seconds"])
    return markers


def build_overlay_frames(tracking: dict[str, Any]) -> dict[str, Any]:
    """Return compact sampled bounding boxes for synced canvas overlays."""
    width, height, fps = get_video_dimensions(tracking)
    frames = [
        {
            "frame": int(rec.get("frame", 0)),
            "timestamp_seconds": float(rec.get("timestamp_seconds", 0.0)),
            "players": [
                {
                    "track_id": int(p["track_id"]),
                    "x": round(float(p["x"]), 1),
                    "y": round(float(p["y"]), 1),
                    "w": round(float(p["width"]), 1),
                    "h": round(float(p["height"]), 1),
                    "conf": round(float(p["confidence"]), 2),
                }
                for p in rec.get("players") or []
            ],
            "ball": [
                {
                    "track_id": int(b["track_id"]),
                    "x": round(float(b["x"]), 1),
                    "y": round(float(b["y"]), 1),
                    "w": round(float(b["width"]), 1),
                    "h": round(float(b["height"]), 1),
                    "conf": round(float(b["confidence"]), 2),
                }
                for b in rec.get("ball") or []
            ],
        }
        for rec in tracking.get("records") or []
    ]
    return {"width": width, "height": height, "fps": fps, "frames": frames}
