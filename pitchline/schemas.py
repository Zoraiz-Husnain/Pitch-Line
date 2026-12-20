"""Versioned JSON result schemas and atomic persistence helpers for PitchLine."""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pitchline.exceptions import OutputWriteError

PIPELINE_VERSION = "0.2.0"
TRACKING_SCHEMA_VERSION = "1.0.0"
METRICS_SCHEMA_VERSION = "1.0.0"
AGENT_SCHEMA_VERSION = "1.0.0"

DEFAULT_LIMITATIONS: list[str] = [
    "Track IDs are not player identities.",
    "movement_pixels is in image pixels; metre distances and speeds are estimates from pitch mapping.",
    "Teams come from shirt-colour clustering; referees and goalkeepers may be grouped as 'other'.",
    "Possession is credited to the team of the nearest player to the detected ball.",
    "Shots, goals, and fouls are not inferred.",
]


def utc_now_iso() -> str:
    """Return the current UTC timestamp as an ISO 8601 string with Z suffix."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def generate_run_id() -> str:
    """Generate a unique, sortable run identifier."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    suffix = uuid.uuid4().hex[:8]
    return f"{stamp}-{suffix}"


def write_json_atomic(path: str | Path, payload: dict[str, Any]) -> Path:
    """Write JSON atomically using a temporary file in the target directory."""
    target = Path(path)
    tmp_path: Path | None = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(payload, indent=2)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            prefix=f".{target.stem}_",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(serialized)
        os.replace(tmp_path, target)
    except OSError as exc:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise OutputWriteError(
            f"Failed to write JSON output to {target}: {exc}",
            hint="Verify disk space and write permissions for the target path.",
        ) from exc
    return target


def build_tracking_payload(
    *,
    run_id: str,
    source_video_path: str | Path,
    fps: float,
    width: int,
    height: int,
    total_frames: int,
    analyzed_frames_limit: int,
    analyzed_duration_seconds: float,
    detection_interval: int,
    model_path: str | Path,
    device: str,
    person_class_id: int,
    ball_class_id: int,
    processing_config: dict[str, Any],
    records: list[dict[str, Any]],
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Build a versioned tracking JSON payload with legacy top-level fields preserved."""
    source_path = Path(source_video_path)
    model = Path(model_path)
    video_duration_seconds = round(total_frames / fps, 3) if fps > 0 else 0.0
    analyzed_duration = round(analyzed_duration_seconds, 3)

    return {
        "schema_version": TRACKING_SCHEMA_VERSION,
        "run_id": run_id,
        "pipeline_version": PIPELINE_VERSION,
        "generated_at": generated_at or utc_now_iso(),
        "source_video": {
            "path": str(source_path),
            "filename": source_path.name,
            "fps": float(fps),
            "width": int(width),
            "height": int(height),
            "total_frames": int(total_frames),
            "duration_seconds": video_duration_seconds,
            "analyzed_frames_limit": int(analyzed_frames_limit),
            "analyzed_duration_seconds": analyzed_duration,
        },
        "model": {
            "path": str(model),
            "name": model.name,
            "device": device,
            "person_class_id": int(person_class_id),
            "ball_class_id": int(ball_class_id),
        },
        "processing_config": processing_config,
        # Legacy top-level keys retained for backwards compatibility
        "video": str(source_path),
        "fps": float(fps),
        "width": int(width),
        "height": int(height),
        "frames_analyzed": len(records),
        "detection_interval": int(detection_interval),
        "duration_seconds": analyzed_duration,
        "records": records,
    }


def build_metrics_payload(
    *,
    run_id: str | None,
    source_video: dict[str, Any],
    processing_config: dict[str, Any],
    duration_seconds: float,
    frames_analyzed: int,
    detection_interval: int,
    unique_player_tracks: int,
    ball_visibility_percent: float,
    ball_detections: int,
    ball_average_confidence: float,
    players: list[dict[str, Any]],
    limitations: list[str] | None = None,
    warnings: list[str] | None = None,
    generated_at: str | None = None,
    tactical: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a versioned metrics JSON payload with legacy top-level fields preserved."""
    resolved_limitations = list(limitations) if limitations is not None else list(DEFAULT_LIMITATIONS)
    resolved_warnings = list(warnings) if warnings is not None else []
    calculated_metrics = {
        "duration_seconds": duration_seconds,
        "frames_analyzed": frames_analyzed,
        "detection_interval": detection_interval,
        "unique_player_tracks": unique_player_tracks,
        "ball_visibility_percent": ball_visibility_percent,
        "ball_detections": ball_detections,
        "ball_average_confidence": ball_average_confidence,
        "players": players,
    }
    if tactical is not None:
        calculated_metrics["tactical"] = tactical

    return {
        "schema_version": METRICS_SCHEMA_VERSION,
        "run_id": run_id,
        "generated_at": generated_at or utc_now_iso(),
        "source_video": source_video,
        "processing_config": processing_config,
        "metrics": calculated_metrics,
        "limitations": resolved_limitations,
        "warnings": resolved_warnings,
        # Legacy top-level keys retained for backwards compatibility
        "video": source_video.get("path"),
        "duration_seconds": duration_seconds,
        "frames_analyzed": frames_analyzed,
        "detection_interval": detection_interval,
        "unique_player_tracks": unique_player_tracks,
        "ball_visibility_percent": ball_visibility_percent,
        "ball_detections": ball_detections,
        "ball_average_confidence": ball_average_confidence,
        "players": players,
        "tactical": tactical,
    }


def build_agent_payload(
    *,
    run_id: str | None,
    provider: str,
    model: str | None,
    match_analysis: dict[str, Any],
    highlights_report: dict[str, Any],
    limitations: list[str],
    fallback_used: bool = False,
    fallback_reason: str | None = None,
    requested_provider: str | None = None,
    requested_model: str | None = None,
    ollama_report: str | None = None,
    ollama_error: str | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Build a versioned agent output payload with legacy keys preserved."""
    payload: dict[str, Any] = {
        "schema_version": AGENT_SCHEMA_VERSION,
        "run_id": run_id,
        "provider": provider,
        "model": model,
        "generated_at": generated_at or utc_now_iso(),
        "summary": match_analysis.get("summary", ""),
        "report": highlights_report.get("report", ""),
        "evidence": match_analysis.get("evidence", {}),
        "limitations": list(limitations),
        "candidate_highlights": list(highlights_report.get("candidate_highlights", [])),
        "fallback": {
            "used": bool(fallback_used),
            "reason": fallback_reason,
            "requested_provider": requested_provider or provider,
            "requested_model": requested_model,
            "error": ollama_error,
        },
        # Legacy top-level keys retained for backwards compatibility
        "match_analysis_agent": match_analysis,
        "highlights_and_report_agent": highlights_report,
    }
    if ollama_report is not None:
        payload["ollama_report"] = ollama_report
    if ollama_error is not None:
        payload["ollama_error"] = ollama_error
    return payload
