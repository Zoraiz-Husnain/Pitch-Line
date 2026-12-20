"""Metrics engine derived from PitchLine's sampled tracking records."""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from pathlib import Path
from typing import Any

from pitchline.exceptions import StorageError
from pitchline.logging_utils import get_logger, log_event
from pitchline.progress import PipelineStage
from pitchline.schemas import DEFAULT_LIMITATIONS, build_metrics_payload, write_json_atomic
from pitchline.tactics import compute_tactical_analysis, summarize_tactical

logger = get_logger("metrics")


def load_tracking_data(path: str | Path) -> dict[str, Any]:
    """Load and validate a tracking JSON artifact from disk."""
    target = Path(path)
    if not target.exists() or not target.is_file():
        raise StorageError(
            f"Tracking data file not found: {target}",
            stage=PipelineStage.CALCULATING_METRICS.value,
            hint="Run video tracking first or verify the tracking JSON file path.",
        )
    try:
        raw_text = target.read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise StorageError(
            f"Failed to read tracking data from '{target}': {exc}",
            stage=PipelineStage.CALCULATING_METRICS.value,
            hint="Ensure the file is valid UTF-8 JSON produced by PitchLine.",
        ) from exc

    if not isinstance(data, dict):
        raise StorageError(
            f"Tracking data in '{target}' must be a JSON object.",
            stage=PipelineStage.CALCULATING_METRICS.value,
        )
    return data


def _extract_tracking_context(data: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], str | None]:
    raw_source = data.get("source_video")
    if isinstance(raw_source, dict):
        source_video = dict(raw_source)
    else:
        video_path = data.get("video")
        source_video = {
            "path": video_path,
            "filename": Path(video_path).name if video_path else None,
            "fps": data.get("fps"),
            "width": data.get("width"),
            "height": data.get("height"),
        }

    processing_config = dict(data.get("processing_config") or {})
    run_id = data.get("run_id")
    return source_video, processing_config, run_id


def calculate_metrics(data: dict[str, Any]) -> dict[str, Any]:
    """Calculate transparent prototype metrics from versioned or legacy tracking JSON."""
    if not isinstance(data, dict):
        raise StorageError(
            "Tracking payload must be a dictionary.",
            stage=PipelineStage.CALCULATING_METRICS.value,
        )

    source_video, processing_config, run_id = _extract_tracking_context(data)
    records = data.get("records")
    if records is None:
        records = []
    if not isinstance(records, list):
        raise StorageError(
            "Tracking payload field 'records' must be a list.",
            stage=PipelineStage.CALCULATING_METRICS.value,
        )

    raw_fps = source_video.get("fps") if source_video.get("fps") is not None else data.get("fps")
    fps = float(raw_fps) if raw_fps is not None else 0.0
    detection_interval = int(data.get("detection_interval", processing_config.get("detect_every", 1)) or 1)
    duration_seconds = float(
        data.get("duration_seconds", source_video.get("analyzed_duration_seconds", 0.0)) or 0.0
    )

    warnings: list[str] = []
    if len(records) == 0:
        warnings.append("No tracking records were found in the tracking data.")
    if fps <= 0 and len(records) > 0:
        warnings.append("Video FPS was missing or zero; visible_seconds_estimate could not be computed.")

    player_stats: dict[int, dict[str, Any]] = defaultdict(
        lambda: {"visible_samples": 0, "movement_pixels": 0.0, "confidence_sum": 0.0}
    )
    ball_samples = 0
    ball_detections = 0
    ball_confidence_sum = 0.0
    previous_positions: dict[int, tuple[float, float]] = {}

    for record in records:
        if not isinstance(record, dict):
            continue
        ball_items = record.get("ball") or []
        if ball_items:
            ball_samples += 1
            ball_detections += len(ball_items)
            ball_confidence_sum += sum(float(item["confidence"]) for item in ball_items)

        for player in record.get("players") or []:
            track_id = int(player["track_id"])
            center = (
                float(player["x"]) + float(player["width"]) / 2.0,
                float(player["y"]) + float(player["height"]) / 2.0,
            )
            stats = player_stats[track_id]
            stats["visible_samples"] += 1
            stats["confidence_sum"] += float(player["confidence"])
            if track_id in previous_positions:
                old_x, old_y = previous_positions[track_id]
                stats["movement_pixels"] += ((center[0] - old_x) ** 2 + (center[1] - old_y) ** 2) ** 0.5
            previous_positions[track_id] = center

    players: list[dict[str, Any]] = []
    for track_id, stats in player_stats.items():
        visible_samples = stats["visible_samples"]
        visible_seconds = (
            round(visible_samples * detection_interval / fps, 2) if fps > 0 else 0.0
        )
        players.append(
            {
                "track_id": track_id,
                "visible_samples": visible_samples,
                "visible_seconds_estimate": visible_seconds,
                "movement_pixels": round(stats["movement_pixels"], 2),
                "average_confidence": round(stats["confidence_sum"] / visible_samples, 3),
            }
        )

    players.sort(key=lambda item: item["movement_pixels"], reverse=True)
    sample_count = len(records)
    frames_analyzed = int(data.get("frames_analyzed", sample_count))

    if sample_count > 0 and ball_detections == 0:
        warnings.append("No ball detections survived the current confidence and tracking filters.")
    if sample_count > 0 and len(players) == 0:
        warnings.append("No player tracks were detected in the sampled frames.")

    tactical: dict[str, Any] | None = None
    if sample_count > 0:
        try:
            tactical = summarize_tactical(compute_tactical_analysis(data))
        except Exception as exc:  # tactical analytics must never break the core metrics
            warnings.append(f"Tactical analysis failed: {exc}")
    if tactical is not None:
        physical_by_track = {p["track_id"]: p for p in tactical["physical"]["players"]}
        for player in players:
            extra = physical_by_track.get(player["track_id"])
            if extra:
                player.update(
                    team=extra["team"],
                    distance_m=extra["distance_m"],
                    top_speed_kmh=extra["top_speed_kmh"],
                    avg_speed_kmh=extra["avg_speed_kmh"],
                )

    return build_metrics_payload(
        run_id=run_id,
        source_video=source_video,
        processing_config=processing_config,
        duration_seconds=duration_seconds,
        frames_analyzed=frames_analyzed,
        detection_interval=detection_interval,
        unique_player_tracks=len(players),
        ball_visibility_percent=round((ball_samples / sample_count) * 100, 2) if sample_count else 0.0,
        ball_detections=ball_detections,
        ball_average_confidence=round(ball_confidence_sum / ball_detections, 3) if ball_detections else 0.0,
        players=players,
        limitations=list(DEFAULT_LIMITATIONS),
        warnings=warnings,
        tactical=tactical,
    )


def write_metrics(
    tracking_path: str | Path,
    output_path: str | Path = "match_metrics.json",
) -> dict[str, Any]:
    """Load tracking JSON, calculate structured metrics, and write output JSON."""
    data = load_tracking_data(tracking_path)
    metrics = calculate_metrics(data)
    write_json_atomic(output_path, metrics)
    log_event(
        logger,
        logging.INFO,
        "Calculated tracking metrics",
        run_id=metrics.get("run_id"),
        stage=PipelineStage.CALCULATING_METRICS.value,
        input_path=tracking_path,
        unique_player_tracks=metrics.get("unique_player_tracks"),
        ball_detections=metrics.get("ball_detections"),
        warning_count=len(metrics.get("warnings", [])),
    )
    return metrics
