"""Focused tests for SQLite migrations, repository persistence, and ArtifactService."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from pitchline.artifacts import ArtifactService
from pitchline.db import SCHEMA_VERSION, get_schema_version, init_db
from pitchline.exceptions import StorageError
from pitchline.repository import DEFAULT_PROJECT_ID, PitchLineRepository


def test_sqlite_schema_migrations_and_wal_mode(tmp_path: Path) -> None:
    db_path = tmp_path / "pitchline.db"
    version_first = init_db(db_path)
    version_second = init_db(db_path)

    assert version_first == SCHEMA_VERSION
    assert version_second == SCHEMA_VERSION
    assert get_schema_version(db_path) == SCHEMA_VERSION

    conn = sqlite3.connect(db_path)
    try:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        journal_mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
    finally:
        conn.close()

    expected_tables = {
        "schema_migrations",
        "projects",
        "matches",
        "videos",
        "processing_configurations",
        "analysis_jobs",
        "job_events",
        "analysis_results",
        "reports",
        "artifacts",
        "candidate_highlights",
        "app_settings",
    }
    assert expected_tables.issubset(tables)
    assert str(journal_mode).lower() == "wal"


def test_videos_store_paths_and_metadata_not_raw_video_bytes(tmp_path: Path) -> None:
    db_path = tmp_path / "pitchline.db"
    repo = PitchLineRepository(db_path)
    project = repo.ensure_default_project()
    match = repo.create_match(project["id"], "Test Match")
    sample_video = tmp_path / "clip.mp4"
    sample_video.write_bytes(b"RAW_VIDEO_BINARY_CONTENT")

    video = repo.create_video(
        match["id"],
        sample_video,
        source_type="local",
        size_bytes=sample_video.stat().st_size,
        fps=30.0,
        width=1280,
        height=720,
        total_frames=90,
        duration_seconds=3.0,
    )
    assert video["file_path"] == str(sample_video)
    assert video["filename"] == "clip.mp4"

    conn = sqlite3.connect(db_path)
    try:
        cols = [row[1] for row in conn.execute("PRAGMA table_info(videos)").fetchall()]
    finally:
        conn.close()
    assert "blob" not in " ".join(cols).lower()
    assert "video_bytes" not in cols


def test_artifact_service_directory_layout_exports_and_opt_in_cleanup(tmp_path: Path) -> None:
    service = ArtifactService(tmp_path / "runtime")
    paths = service.prepare_job_directories(DEFAULT_PROJECT_ID, "match-01", "job-01")

    expected_dir = tmp_path / "runtime" / "projects" / DEFAULT_PROJECT_ID / "matches" / "match-01" / "jobs" / "job-01"
    assert paths.job_dir == expected_dir
    assert paths.tracking_path == expected_dir / "tracking.json"
    assert paths.metrics_path == expected_dir / "metrics.json"
    assert paths.agent_results_path == expected_dir / "agent_results.json"
    assert paths.preview_path == expected_dir / "preview.mp4"
    assert paths.reports_dir.is_dir()
    assert paths.highlights_dir.is_dir()

    md_path = service.export_markdown_report(
        paths,
        {"id": "job-01", "match_title": "Test Match", "project_name": "Local Matches", "video_filename": "clip.mp4"},
        {
            "metrics": {"duration_seconds": 5.0, "frames_analyzed": 30, "detection_interval": 5, "unique_player_tracks": 2, "ball_visibility_percent": 0.0, "ball_detections": 0},
            "warnings": ["No ball detections survived the current confidence and tracking filters."],
            "limitations": ["Track IDs are not player identities."],
        },
        {
            "provider": "local-rules",
            "model": None,
            "generated_at": "2026-12-09T10:00:00Z",
            "summary": "Summary line.",
            "report": "Report line.",
            "candidate_highlights": [{"track_id": 1, "movement_pixels": 45.0, "reason": "High estimated movement"}],
            "limitations": ["Track IDs are not player identities."],
        },
    )
    assert md_path.exists()
    assert "Track #1" in md_path.read_text(encoding="utf-8")

    summary = service.get_storage_summary()
    assert summary["job_count"] == 1
    assert summary["file_count"] >= 1

    # Path traversal is rejected
    with pytest.raises(StorageError):
        service.get_job_paths("../escape", "m1", "j1")

    # Explicit opt-in deletion removes only that job folder
    assert service.delete_job_artifacts(DEFAULT_PROJECT_ID, "match-01", "job-01") is True
    assert not expected_dir.exists()


def test_settings_persist_in_sqlite_across_repository_instances(tmp_path: Path) -> None:
    db_path = tmp_path / "pitchline.db"
    repo1 = PitchLineRepository(db_path)
    repo1.update_settings({"default_profile": "quick", "device": "cpu", "retention_days": 14})

    repo2 = PitchLineRepository(db_path)
    loaded = repo2.get_settings()
    assert loaded["default_profile"] == "quick"
    assert loaded["device"] == "cpu"
    assert loaded["retention_days"] == 14
