"""Focused tests for Phase 3 visual analytics, schema v2 migration, and highlight review."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from pitchline.analytics import (
    annotate_frame,
    build_heatmap,
    build_positions,
    build_timeline,
    compute_highlight_window,
    find_record,
    frames_in_window,
    rank_tracks_by_movement,
    read_video_frame,
)
from pitchline.artifacts import ArtifactService
from pitchline.config import ProcessingConfig
from pitchline.db import MIGRATIONS, SCHEMA_VERSION, connect_db, get_schema_version, init_db
from pitchline.exceptions import StorageError, VideoDecodeError
from pitchline.jobs import JobManager
from pitchline.pipeline import PitchLineService
from pitchline.progress import PipelineStage
from pitchline.repository import PitchLineRepository
from pitchline.review import HighlightReviewService, load_completed_tracking
from pitchline.schemas import build_tracking_payload, write_json_atomic
from pitchline.worker import execute_job

ROOT = Path(__file__).resolve().parent.parent


def _sample_tracking() -> dict:
    return {
        "schema_version": "1.0.0",
        "run_id": "run-analytics-1",
        "source_video": {"path": "match_video.mp4", "width": 1280, "height": 720, "fps": 30.0},
        "detection_interval": 5,
        "records": [
            {
                "frame": 0,
                "timestamp_seconds": 0.0,
                "players": [
                    {"track_id": 1, "x": 90.0, "y": 80.0, "width": 20.0, "height": 40.0, "confidence": 0.8},
                    {"track_id": 2, "x": 500.0, "y": 300.0, "width": 20.0, "height": 40.0, "confidence": 0.7},
                ],
                "ball": [{"track_id": 0, "x": 600.0, "y": 350.0, "width": 10.0, "height": 10.0, "confidence": 0.6}],
            },
            {
                "frame": 5,
                "timestamp_seconds": 0.167,
                "players": [
                    {"track_id": 1, "x": 93.0, "y": 84.0, "width": 20.0, "height": 40.0, "confidence": 0.85},
                    {"track_id": 2, "x": 520.0, "y": 300.0, "width": 20.0, "height": 40.0, "confidence": 0.75},
                ],
                "ball": [],
            },
            {
                "frame": 10,
                "timestamp_seconds": 0.333,
                "players": [
                    {"track_id": 1, "x": 93.0, "y": 84.0, "width": 20.0, "height": 40.0, "confidence": 0.9},
                    {"track_id": 2, "x": 550.0, "y": 300.0, "width": 20.0, "height": 40.0, "confidence": 0.8},
                ],
                "ball": [{"track_id": 0, "x": 610.0, "y": 355.0, "width": 10.0, "height": 10.0, "confidence": 0.65}],
            },
        ],
    }


def test_positions_ranking_heatmap_and_timeline() -> None:
    tracking = _sample_tracking()

    player_pos = build_positions(tracking, kind="players")
    ball_pos = build_positions(tracking, kind="ball")
    assert len(player_pos) == 6
    assert len(ball_pos) == 2
    assert player_pos[0] == {
        "frame": 0,
        "timestamp_seconds": 0.0,
        "track_id": 1,
        "x": 100.0,
        "y": 100.0,
        "confidence": 0.8,
    }

    ranked = rank_tracks_by_movement(tracking)
    assert [r["track_id"] for r in ranked] == [2, 1]
    assert ranked[0]["movement_pixels"] == 50.0
    assert ranked[1]["movement_pixels"] == 5.0

    cells = build_heatmap(player_pos, width=1280, height=720, bins_x=8, bins_y=4)
    assert sum(c["count"] for c in cells) == 6
    assert all(c["count"] > 0 for c in cells)
    assert build_heatmap([], width=1280, height=720) == []

    timeline = build_timeline(tracking)
    assert len(timeline) == 3
    assert timeline[0]["players_visible"] == 2
    assert timeline[0]["ball_visible"] is True
    assert timeline[0]["activity_pixels"] == 0.0
    assert timeline[1]["ball_visible"] is False
    assert timeline[1]["activity_pixels"] == 25.0  # Track 1 moved 5 + Track 2 moved 20
    assert timeline[2]["activity_pixels"] == 30.0
    assert build_timeline({"records": []}) == []


def test_highlight_window_record_lookup_and_frame_strip() -> None:
    tracking = _sample_tracking()

    win = compute_highlight_window(tracking, track_id=2, window_seconds=0.1)
    assert win is not None
    assert win["peak_frame"] == 10
    assert win["start_frame"] == 5
    assert win["end_frame"] == 10
    assert win["window_movement_pixels"] == 30.0

    single_tracking = {
        "records": [
            {
                "frame": 15,
                "timestamp_seconds": 0.5,
                "players": [{"track_id": 9, "x": 10.0, "y": 10.0, "width": 10.0, "height": 10.0, "confidence": 0.9}],
                "ball": [],
            }
        ]
    }
    single_win = compute_highlight_window(single_tracking, track_id=9)
    assert single_win == {
        "start_seconds": 0.5,
        "end_seconds": 0.5,
        "start_frame": 15,
        "end_frame": 15,
        "peak_frame": 15,
        "window_movement_pixels": 0.0,
    }
    assert compute_highlight_window(tracking, track_id=999) is None

    assert find_record(tracking, 5)["frame"] == 5
    assert find_record(tracking, 4)["frame"] == 5
    assert find_record(tracking, 1)["frame"] == 0

    many_records = {"records": [{"frame": i * 5} for i in range(20)]}
    strip = frames_in_window(many_records, 0, 95, limit=6)
    assert len(strip) == 6
    assert strip[0] == 0 and strip[-1] == 95


def test_read_and_annotate_real_video_frame(tmp_path: Path) -> None:
    sample_video = ROOT / "match_video.mp4"
    frame = read_video_frame(sample_video, 0)
    assert frame.shape == (720, 1280, 3)
    assert frame.dtype == np.uint8

    record = _sample_tracking()["records"][0]
    annotated = annotate_frame(frame, record, focus_track_id=1)
    assert annotated.shape == frame.shape
    assert not np.array_equal(annotated, frame)

    with pytest.raises(VideoDecodeError):
        read_video_frame(tmp_path / "missing.mp4", 0)


def test_schema_v1_to_v2_migration_and_review_backfill(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_v1.db"
    conn = connect_db(db_path)
    try:
        with conn:
            conn.execute("CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);")
            conn.executescript(MIGRATIONS[1])
            conn.execute("INSERT INTO schema_migrations (version, applied_at) VALUES (1, '2026-12-09T00:00:00Z');")
            conn.execute(
                "INSERT INTO projects (id, name, description, created_at, updated_at) VALUES ('p1', 'Proj', '', '2026-12-09T00:00:00Z', '2026-12-09T00:00:00Z');"
            )
            conn.execute(
                "INSERT INTO matches (id, project_id, title, created_at) VALUES ('m1', 'p1', 'Match', '2026-12-09T00:00:00Z');"
            )
            conn.execute(
                "INSERT INTO videos (id, match_id, file_path, filename, created_at) VALUES ('v1', 'm1', 'match_video.mp4', 'match_video.mp4', '2026-12-09T00:00:00Z');"
            )
            conn.execute(
                "INSERT INTO processing_configurations (id, profile_name, config_json, created_at) VALUES ('c1', 'balanced', '{}', '2026-12-09T00:00:00Z');"
            )
            conn.execute(
                """
                INSERT INTO analysis_jobs (
                    id, project_id, match_id, video_id, config_id, input_video_path,
                    status, job_dir, created_at, updated_at
                ) VALUES ('j1', 'p1', 'm1', 'v1', 'c1', 'match_video.mp4', 'completed', ?, '2026-12-09T00:00:00Z', '2026-12-09T00:00:00Z')
                """,
                (str(tmp_path / "runtime" / "projects" / "p1" / "matches" / "m1" / "jobs" / "j1"),),
            )
            conn.execute(
                """
                INSERT INTO candidate_highlights (id, job_id, rank, track_id, movement_pixels, reason, review_status, created_at)
                VALUES ('hl-old', 'j1', 1, 2, 50.0, 'High movement', 'pending_review', '2026-12-09T00:00:00Z')
                """
            )
    finally:
        conn.close()

    assert get_schema_version(db_path) == 1
    upgraded_version = init_db(db_path)
    assert upgraded_version == SCHEMA_VERSION == 3

    repo = PitchLineRepository(db_path)
    artifacts = ArtifactService(tmp_path / "runtime")
    review_service = HighlightReviewService(repo, artifacts)

    job = repo.get_job("j1")
    assert job is not None
    backfilled = review_service.ensure_timing("j1", _sample_tracking())
    assert len(backfilled) == 1
    assert backfilled[0]["start_seconds"] == 0.0
    assert backfilled[0]["end_seconds"] == 0.333
    assert backfilled[0]["peak_frame"] == 10

    approved = review_service.set_review(job, "hl-old", review_status="approved", review_note="Clear sprint on wing")
    assert approved["review_status"] == "approved"
    assert approved["review_note"] == "Clear sprint on wing"
    assert approved["reviewed_at"] is not None

    review_file = Path(job["job_dir"]) / "highlights" / "review.json"
    assert review_file.exists()
    review_data = json.loads(review_file.read_text(encoding="utf-8"))
    assert review_data["highlights"][0]["review_status"] == "approved"
    assert review_data["highlights"][0]["review_note"] == "Clear sprint on wing"

    dismissed = review_service.set_review(job, "hl-old", review_status="dismissed", review_note="False positive")
    assert dismissed["review_status"] == "dismissed"

    reset = review_service.set_review(job, "hl-old", review_status="pending_review")
    assert reset["review_status"] == "pending_review"
    assert reset["reviewed_at"] is None

    with pytest.raises(StorageError):
        review_service.set_review(job, "hl-old", review_status="invalid_state")


def test_worker_stores_timestamped_highlights_and_stale_guard_blocks_noncompleted(tmp_path: Path) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"fake")
    model = tmp_path / "yolo11n.pt"
    model.write_bytes(b"weights")

    repo = PitchLineRepository(tmp_path / "pitchline.db")
    artifacts = ArtifactService(tmp_path / "runtime")
    manager = JobManager(repo, artifacts, project_root=tmp_path)

    def fake_video_processor(config: ProcessingConfig, *, run_id: str, progress_tracker, cancel_check, show_progress_bar: bool) -> dict:
        progress_tracker.emit(PipelineStage.TRACKING, 75.0, frames_processed=10, total_frames=10, message="Done")
        payload = build_tracking_payload(
            run_id=run_id,
            source_video_path=config.source_video,
            fps=30.0,
            width=1280,
            height=720,
            total_frames=10,
            analyzed_frames_limit=10,
            analyzed_duration_seconds=0.333,
            detection_interval=5,
            model_path=config.model_path,
            device="cpu",
            person_class_id=0,
            ball_class_id=32,
            processing_config=config.to_dict(),
            records=_sample_tracking()["records"],
        )
        write_json_atomic(config.tracking_output_path, payload)
        return payload

    job = manager.create_job(source_video=video, model_path=model, analysis_only=True, device="cpu")
    execute_job(repo.db_path, job["id"], service=PitchLineService(video_processor=fake_video_processor))

    view = manager.get_job_view(job["id"])
    assert view is not None
    assert view["highlights"][0]["start_seconds"] == 0.0
    assert view["highlights"][0]["end_seconds"] == 0.333
    assert view["highlights"][0]["peak_frame"] == 10
    assert load_completed_tracking(view) is not None

    # Stale-result guard: failed job view never loads tracking even if a file sits on disk
    failed_job = manager.create_job(source_video=tmp_path / "missing.mp4", model_path=model, analysis_only=True, device="cpu")
    execute_job(repo.db_path, failed_job["id"], service=PitchLineService())
    Path(failed_job["tracking_output_path"]).write_text(json.dumps(_sample_tracking()), encoding="utf-8")
    failed_view = manager.get_job_view(failed_job["id"])
    assert load_completed_tracking(failed_view) is None
