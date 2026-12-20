"""Focused tests for PitchLine metrics calculation and schema compliance."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pitchline.exceptions import StorageError
from pitchline.metrics_engine import calculate_metrics, load_tracking_data, write_metrics
from pitchline.schemas import METRICS_SCHEMA_VERSION


def test_empty_tracking_records_produces_zeroes_and_warning() -> None:
    payload = {
        "schema_version": "1.0.0",
        "run_id": "run-empty",
        "source_video": {"path": "clip.mp4", "filename": "clip.mp4", "fps": 30.0},
        "processing_config": {"detect_every": 5},
        "detection_interval": 5,
        "duration_seconds": 0.0,
        "frames_analyzed": 0,
        "records": [],
    }
    metrics = calculate_metrics(payload)

    assert metrics["schema_version"] == METRICS_SCHEMA_VERSION
    assert metrics["run_id"] == "run-empty"
    assert metrics["unique_player_tracks"] == 0
    assert metrics["ball_detections"] == 0
    assert metrics["ball_visibility_percent"] == 0.0
    assert metrics["ball_average_confidence"] == 0.0
    assert metrics["players"] == []
    assert "No tracking records" in " ".join(metrics["warnings"])
    assert len(metrics["limitations"]) >= 3


def test_no_ball_detections_sets_ball_zero_and_adds_warning() -> None:
    payload = {
        "run_id": "run-noball",
        "video": "clip.mp4",
        "fps": 30.0,
        "detection_interval": 5,
        "duration_seconds": 1.0,
        "frames_analyzed": 2,
        "records": [
            {
                "frame": 0,
                "timestamp_seconds": 0.0,
                "players": [
                    {"track_id": 7, "x": 10.0, "y": 20.0, "width": 20.0, "height": 40.0, "confidence": 0.8}
                ],
                "ball": [],
            },
            {
                "frame": 5,
                "timestamp_seconds": 0.167,
                "players": [
                    {"track_id": 7, "x": 13.0, "y": 24.0, "width": 20.0, "height": 40.0, "confidence": 0.9}
                ],
                "ball": [],
            },
        ],
    }
    metrics = calculate_metrics(payload)

    assert metrics["ball_detections"] == 0
    assert metrics["ball_visibility_percent"] == 0.0
    assert metrics["ball_average_confidence"] == 0.0
    assert metrics["unique_player_tracks"] == 1
    assert any("No ball detections" in w for w in metrics["warnings"])


def test_single_player_track_movement_and_visible_seconds() -> None:
    # Center moves from (20, 40) to (23, 44): distance = sqrt(3^2 + 4^2) = 5.0 pixels
    payload = {
        "video": "clip.mp4",
        "fps": 25.0,
        "detection_interval": 5,
        "duration_seconds": 0.4,
        "frames_analyzed": 2,
        "records": [
            {
                "frame": 0,
                "timestamp_seconds": 0.0,
                "players": [
                    {"track_id": 1, "x": 10.0, "y": 20.0, "width": 20.0, "height": 40.0, "confidence": 0.6}
                ],
                "ball": [{"track_id": 0, "x": 100.0, "y": 100.0, "width": 8.0, "height": 8.0, "confidence": 0.5}],
            },
            {
                "frame": 5,
                "timestamp_seconds": 0.2,
                "players": [
                    {"track_id": 1, "x": 13.0, "y": 24.0, "width": 20.0, "height": 40.0, "confidence": 0.8}
                ],
                "ball": [],
            },
        ],
    }
    metrics = calculate_metrics(payload)
    player = metrics["players"][0]

    assert player["track_id"] == 1
    assert player["visible_samples"] == 2
    assert player["visible_seconds_estimate"] == 0.4
    assert player["movement_pixels"] == 5.0
    assert player["average_confidence"] == 0.7
    assert metrics["ball_visibility_percent"] == 50.0
    assert metrics["ball_detections"] == 1
    assert metrics["ball_average_confidence"] == 0.5
    assert metrics["warnings"] == []


def test_multiple_player_tracks_sorted_descending_by_movement() -> None:
    payload = {
        "video": "match.mp4",
        "fps": 30.0,
        "detection_interval": 1,
        "duration_seconds": 0.1,
        "frames_analyzed": 2,
        "records": [
            {
                "frame": 0,
                "timestamp_seconds": 0.0,
                "players": [
                    {"track_id": 1, "x": 0.0, "y": 0.0, "width": 10.0, "height": 10.0, "confidence": 0.7},
                    {"track_id": 2, "x": 0.0, "y": 0.0, "width": 10.0, "height": 10.0, "confidence": 0.9},
                ],
                "ball": [],
            },
            {
                "frame": 1,
                "timestamp_seconds": 0.033,
                "players": [
                    {"track_id": 1, "x": 2.0, "y": 0.0, "width": 10.0, "height": 10.0, "confidence": 0.7},
                    {"track_id": 2, "x": 10.0, "y": 0.0, "width": 10.0, "height": 10.0, "confidence": 0.9},
                ],
                "ball": [],
            },
        ],
    }
    metrics = calculate_metrics(payload)

    assert metrics["unique_player_tracks"] == 2
    assert [p["track_id"] for p in metrics["players"]] == [2, 1]
    assert metrics["metrics"]["players"][0]["movement_pixels"] == 10.0
    assert metrics["metrics"]["players"][1]["movement_pixels"] == 2.0
    # Verify required schema envelope fields
    for field in ("schema_version", "run_id", "generated_at", "source_video", "processing_config", "metrics", "limitations", "warnings"):
        assert field in metrics


def test_load_and_write_metrics_storage_errors(tmp_path: Path) -> None:
    with pytest.raises(StorageError):
        load_tracking_data(tmp_path / "missing.json")

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not-valid-json", encoding="utf-8")
    with pytest.raises(StorageError):
        load_tracking_data(corrupt)

    valid_tracking = tmp_path / "tracking.json"
    valid_tracking.write_text(
        json.dumps({"video": "clip.mp4", "fps": 30.0, "detection_interval": 5, "duration_seconds": 0.0, "records": []}),
        encoding="utf-8",
    )
    out = tmp_path / "metrics.json"
    written = write_metrics(valid_tracking, out)
    assert out.exists()
    assert json.loads(out.read_text(encoding="utf-8"))["schema_version"] == written["schema_version"]
