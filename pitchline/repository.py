"""SQLite repository/data-access layer for PitchLine."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from pitchline.db import DEFAULT_DB_PATH, connect_db, init_db
from pitchline.exceptions import StorageError
from pitchline.schemas import utc_now_iso

DEFAULT_PROJECT_ID = "default-project"
DEFAULT_PROJECT_NAME = "Local Matches"

JOB_STATUSES = ("queued", "running", "completed", "failed", "cancelled", "interrupted")
ACTIVE_JOB_STATUSES = {"queued", "running"}
HIGHLIGHT_REVIEW_STATUSES = ("pending_review", "approved", "rejected", "dismissed")
TERMINAL_JOB_STATUSES = {"completed", "failed", "cancelled", "interrupted"}

DEFAULT_APP_SETTINGS: dict[str, Any] = {
    "default_profile": "balanced",
    "model_path": "yolo11s.pt",
    "output_dir": "runtime",
    "ollama_url": "http://localhost:11434",
    "ollama_model": "qwen2.5:0.5b",
    "device": "auto",
    "retention_days": 0,
    "poll_interval_seconds": 1.5,
    "show_event_log": True,
}


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _short_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


class PitchLineRepository:
    """Persists projects, matches, videos, jobs, results, reports, artifacts, and settings."""

    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        init_db(self.db_path)
        self.ensure_default_project()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        conn = connect_db(self.db_path)
        try:
            with conn:
                yield conn
        except sqlite3.Error as exc:
            raise StorageError(
                f"Database operation failed on '{self.db_path}': {exc}",
                hint="Retry the operation or check database file permissions.",
            ) from exc
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Projects, matches, videos, configurations
    # ------------------------------------------------------------------
    def ensure_default_project(self) -> dict[str, Any]:
        """Ensure the default local project exists and return it."""
        now = utc_now_iso()
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (DEFAULT_PROJECT_ID,)).fetchone()
            if row is not None:
                return dict(row)
            conn.execute(
                """
                INSERT INTO projects (id, name, description, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    DEFAULT_PROJECT_ID,
                    DEFAULT_PROJECT_NAME,
                    "Default local workspace for match analyses.",
                    now,
                    now,
                ),
            )
            created = conn.execute("SELECT * FROM projects WHERE id = ?", (DEFAULT_PROJECT_ID,)).fetchone()
            assert created is not None
            return dict(created)

    def create_project(
        self,
        name: str,
        *,
        project_id: str | None = None,
        description: str = "",
    ) -> dict[str, Any]:
        """Create or return an existing project."""
        pid = project_id or _short_id("proj")
        now = utc_now_iso()
        with self._connection() as conn:
            existing = conn.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone()
            if existing is not None:
                return dict(existing)
            conn.execute(
                """
                INSERT INTO projects (id, name, description, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (pid, name.strip() or DEFAULT_PROJECT_NAME, description, now, now),
            )
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone()
            assert row is not None
            return dict(row)

    def get_project(self, project_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            return _row_to_dict(conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone())

    def list_projects(self) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute("SELECT * FROM projects ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]

    def create_match(
        self,
        project_id: str,
        title: str,
        *,
        match_id: str | None = None,
        competition: str = "",
        match_date: str = "",
        notes: str = "",
    ) -> dict[str, Any]:
        mid = match_id or _short_id("match")
        now = utc_now_iso()
        with self._connection() as conn:
            existing = conn.execute("SELECT * FROM matches WHERE id = ?", (mid,)).fetchone()
            if existing is not None:
                return dict(existing)
            conn.execute(
                """
                INSERT INTO matches (id, project_id, title, competition, match_date, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (mid, project_id, title.strip() or "Untitled match", competition, match_date, notes, now),
            )
            row = conn.execute("SELECT * FROM matches WHERE id = ?", (mid,)).fetchone()
            assert row is not None
            return dict(row)

    def get_match(self, match_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            return _row_to_dict(conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone())

    def list_matches(self, project_id: str | None = None) -> list[dict[str, Any]]:
        with self._connection() as conn:
            if project_id:
                rows = conn.execute(
                    "SELECT * FROM matches WHERE project_id = ? ORDER BY created_at DESC",
                    (project_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM matches ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]

    def create_video(
        self,
        match_id: str,
        file_path: str | Path,
        *,
        video_id: str | None = None,
        source_type: str = "local",
        size_bytes: int = 0,
        fps: float | None = None,
        width: int | None = None,
        height: int | None = None,
        total_frames: int | None = None,
        duration_seconds: float | None = None,
    ) -> dict[str, Any]:
        vid = video_id or _short_id("vid")
        path = Path(file_path)
        now = utc_now_iso()
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO videos (
                    id, match_id, file_path, filename, source_type, size_bytes,
                    fps, width, height, total_frames, duration_seconds, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    vid,
                    match_id,
                    str(path),
                    path.name,
                    source_type,
                    int(size_bytes),
                    fps,
                    width,
                    height,
                    total_frames,
                    duration_seconds,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM videos WHERE id = ?", (vid,)).fetchone()
            assert row is not None
            return dict(row)

    def get_video(self, video_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            return _row_to_dict(conn.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone())

    def create_configuration(
        self,
        profile_name: str,
        config_dict: dict[str, Any],
        *,
        config_id: str | None = None,
    ) -> dict[str, Any]:
        cid = config_id or _short_id("cfg")
        now = utc_now_iso()
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO processing_configurations (id, profile_name, config_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (cid, profile_name, json.dumps(config_dict), now),
            )
            row = conn.execute("SELECT * FROM processing_configurations WHERE id = ?", (cid,)).fetchone()
            assert row is not None
            return dict(row)

    def get_configuration(self, config_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT * FROM processing_configurations WHERE id = ?",
                (config_id,),
            ).fetchone()
            if row is None:
                return None
            data = dict(row)
            data["config"] = json.loads(data["config_json"])
            return data

    # ------------------------------------------------------------------
    # Analysis jobs and events
    # ------------------------------------------------------------------
    def create_job(
        self,
        *,
        job_id: str,
        project_id: str,
        match_id: str,
        video_id: str,
        config_id: str,
        input_video_path: str | Path,
        job_dir: str | Path,
        tracking_output_path: str | Path,
        metrics_output_path: str | Path,
        agent_output_path: str | Path,
        preview_output_path: str | Path | None = None,
        total_frames: int = 0,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO analysis_jobs (
                    id, project_id, match_id, video_id, config_id,
                    input_video_path, status, progress, current_stage,
                    frames_processed, total_frames, elapsed_seconds,
                    eta_seconds, worker_pid, cancel_requested,
                    job_dir, tracking_output_path, metrics_output_path,
                    agent_output_path, preview_output_path,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 'queued', 0.0, 'queued', 0, ?, 0.0, NULL, NULL, 0, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    project_id,
                    match_id,
                    video_id,
                    config_id,
                    str(input_video_path),
                    int(total_frames),
                    str(job_dir),
                    str(tracking_output_path),
                    str(metrics_output_path),
                    str(agent_output_path),
                    str(preview_output_path) if preview_output_path else None,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO job_events (job_id, timestamp, level, stage, message)
                VALUES (?, ?, 'info', 'queued', ?)
                """,
                (job_id, now, "Job created and queued for background processing."),
            )
            row = conn.execute("SELECT * FROM analysis_jobs WHERE id = ?", (job_id,)).fetchone()
            assert row is not None
            return dict(row)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT j.*, m.title AS match_title, p.name AS project_name,
                       v.filename AS video_filename, v.fps AS video_fps,
                       v.width AS video_width, v.height AS video_height,
                       v.duration_seconds AS video_duration_seconds,
                       pc.profile_name AS profile_name, pc.config_json AS config_json
                FROM analysis_jobs j
                JOIN matches m ON m.id = j.match_id
                JOIN projects p ON p.id = j.project_id
                JOIN videos v ON v.id = j.video_id
                JOIN processing_configurations pc ON pc.id = j.config_id
                WHERE j.id = ?
                """,
                (job_id,),
            ).fetchone()
            if row is None:
                return None
            data = dict(row)
            data["config"] = json.loads(data["config_json"])
            return data

    def list_jobs(
        self,
        *,
        limit: int = 50,
        status: str | None = None,
        project_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if status:
            clauses.append("j.status = ?")
            params.append(status)
        if project_id:
            clauses.append("j.project_id = ?")
            params.append(project_id)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(int(limit))

        with self._connection() as conn:
            rows = conn.execute(
                f"""
                SELECT j.*, m.title AS match_title, p.name AS project_name,
                       v.filename AS video_filename, pc.profile_name AS profile_name
                FROM analysis_jobs j
                JOIN matches m ON m.id = j.match_id
                JOIN projects p ON p.id = j.project_id
                JOIN videos v ON v.id = j.video_id
                JOIN processing_configurations pc ON pc.id = j.config_id
                {where_sql}
                ORDER BY j.created_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def set_worker_pid(self, job_id: str, worker_pid: int) -> None:
        now = utc_now_iso()
        with self._connection() as conn:
            conn.execute(
                "UPDATE analysis_jobs SET worker_pid = ?, updated_at = ? WHERE id = ?",
                (int(worker_pid), now, job_id),
            )

    def mark_job_running(self, job_id: str, worker_pid: int) -> None:
        now = utc_now_iso()
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE analysis_jobs
                SET status = 'running',
                    current_stage = 'validating',
                    worker_pid = ?,
                    started_at = COALESCE(started_at, ?),
                    updated_at = ?
                WHERE id = ?
                """,
                (int(worker_pid), now, now, job_id),
            )

    def update_job_progress(
        self,
        job_id: str,
        *,
        stage: str,
        progress: float,
        frames_processed: int,
        total_frames: int,
        elapsed_seconds: float,
        eta_seconds: float | None,
    ) -> None:
        now = utc_now_iso()
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE analysis_jobs
                SET current_stage = ?,
                    progress = ?,
                    frames_processed = ?,
                    total_frames = CASE WHEN ? > 0 THEN ? ELSE total_frames END,
                    elapsed_seconds = ?,
                    eta_seconds = ?,
                    updated_at = ?
                WHERE id = ? AND status IN ('queued', 'running')
                """,
                (
                    stage,
                    float(progress),
                    int(frames_processed),
                    int(total_frames),
                    int(total_frames),
                    float(elapsed_seconds),
                    float(eta_seconds) if eta_seconds is not None else None,
                    now,
                    job_id,
                ),
            )

    def mark_job_completed(
        self,
        job_id: str,
        *,
        elapsed_seconds: float,
        preview_output_path: str | Path | None = None,
    ) -> None:
        now = utc_now_iso()
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE analysis_jobs
                SET status = 'completed',
                    progress = 100.0,
                    current_stage = 'complete',
                    elapsed_seconds = ?,
                    eta_seconds = 0.0,
                    preview_output_path = COALESCE(?, preview_output_path),
                    completed_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    float(elapsed_seconds),
                    str(preview_output_path) if preview_output_path else None,
                    now,
                    now,
                    job_id,
                ),
            )

    def mark_job_failed(
        self,
        job_id: str,
        *,
        error_type: str,
        error_message: str,
        stage: str | None = None,
        elapsed_seconds: float | None = None,
    ) -> None:
        now = utc_now_iso()
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE analysis_jobs
                SET status = 'failed',
                    current_stage = COALESCE(?, current_stage),
                    error_type = ?,
                    error_message = ?,
                    elapsed_seconds = COALESCE(?, elapsed_seconds),
                    eta_seconds = NULL,
                    completed_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    stage,
                    error_type,
                    error_message,
                    float(elapsed_seconds) if elapsed_seconds is not None else None,
                    now,
                    now,
                    job_id,
                ),
            )

    def mark_job_cancelled(
        self,
        job_id: str,
        *,
        stage: str | None = None,
        elapsed_seconds: float | None = None,
        reason: str = "Processing was cancelled by user.",
    ) -> None:
        now = utc_now_iso()
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE analysis_jobs
                SET status = 'cancelled',
                    cancel_requested = 1,
                    current_stage = COALESCE(?, current_stage),
                    error_type = 'ProcessingCancelledError',
                    error_message = ?,
                    elapsed_seconds = COALESCE(?, elapsed_seconds),
                    eta_seconds = NULL,
                    completed_at = ?,
                    updated_at = ?
                WHERE id = ? AND status IN ('queued', 'running')
                """,
                (
                    stage,
                    reason,
                    float(elapsed_seconds) if elapsed_seconds is not None else None,
                    now,
                    now,
                    job_id,
                ),
            )

    def mark_job_interrupted(self, job_id: str, *, reason: str) -> None:
        now = utc_now_iso()
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE analysis_jobs
                SET status = 'interrupted',
                    error_type = 'WorkerInterruptedError',
                    error_message = ?,
                    eta_seconds = NULL,
                    completed_at = ?,
                    updated_at = ?
                WHERE id = ? AND status IN ('queued', 'running')
                """,
                (reason, now, now, job_id),
            )

    def request_job_cancel(self, job_id: str) -> bool:
        now = utc_now_iso()
        with self._connection() as conn:
            cursor = conn.execute(
                """
                UPDATE analysis_jobs
                SET cancel_requested = 1, updated_at = ?
                WHERE id = ? AND status IN ('queued', 'running')
                """,
                (now, job_id),
            )
            return cursor.rowcount > 0

    def is_cancel_requested(self, job_id: str) -> bool:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT cancel_requested, status FROM analysis_jobs WHERE id = ?",
                (job_id,),
            ).fetchone()
            if row is None:
                return True
            return bool(row["cancel_requested"]) or row["status"] == "cancelled"

    def add_job_event(
        self,
        job_id: str,
        stage: str,
        message: str,
        *,
        level: str = "info",
    ) -> None:
        now = utc_now_iso()
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO job_events (job_id, timestamp, level, stage, message)
                VALUES (?, ?, ?, ?, ?)
                """,
                (job_id, now, level, stage, message),
            )

    def list_job_events(self, job_id: str, *, limit: int = 200) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM job_events
                WHERE job_id = ?
                ORDER BY id ASC
                LIMIT ?
                """,
                (job_id, int(limit)),
            ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Results, reports, artifacts, candidate highlights
    # ------------------------------------------------------------------
    def save_analysis_result(self, job_id: str, metrics_payload: dict[str, Any]) -> None:
        now = utc_now_iso()
        core = metrics_payload.get("metrics") if isinstance(metrics_payload.get("metrics"), dict) else metrics_payload
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO analysis_results (
                    job_id, schema_version, duration_seconds, frames_analyzed,
                    detection_interval, unique_player_tracks, ball_visibility_percent,
                    ball_detections, ball_average_confidence, metrics_json,
                    warnings_json, limitations_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    schema_version = excluded.schema_version,
                    duration_seconds = excluded.duration_seconds,
                    frames_analyzed = excluded.frames_analyzed,
                    detection_interval = excluded.detection_interval,
                    unique_player_tracks = excluded.unique_player_tracks,
                    ball_visibility_percent = excluded.ball_visibility_percent,
                    ball_detections = excluded.ball_detections,
                    ball_average_confidence = excluded.ball_average_confidence,
                    metrics_json = excluded.metrics_json,
                    warnings_json = excluded.warnings_json,
                    limitations_json = excluded.limitations_json
                """,
                (
                    job_id,
                    str(metrics_payload.get("schema_version", "1.0.0")),
                    float(core.get("duration_seconds", 0.0)),
                    int(core.get("frames_analyzed", 0)),
                    int(core.get("detection_interval", 1)),
                    int(core.get("unique_player_tracks", 0)),
                    float(core.get("ball_visibility_percent", 0.0)),
                    int(core.get("ball_detections", 0)),
                    float(core.get("ball_average_confidence", 0.0)),
                    json.dumps(metrics_payload),
                    json.dumps(metrics_payload.get("warnings", [])),
                    json.dumps(metrics_payload.get("limitations", [])),
                    now,
                ),
            )

    def get_analysis_result(self, job_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM analysis_results WHERE job_id = ?", (job_id,)).fetchone()
            if row is None:
                return None
            data = dict(row)
            data["payload"] = json.loads(data["metrics_json"])
            data["warnings"] = json.loads(data["warnings_json"])
            data["limitations"] = json.loads(data["limitations_json"])
            return data

    def save_report(self, job_id: str, agent_payload: dict[str, Any]) -> str:
        report_id = _short_id("rep")
        now = utc_now_iso()
        fallback = agent_payload.get("fallback") or {}
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO reports (
                    id, job_id, schema_version, provider, model,
                    summary, report_text, ollama_report, ollama_error,
                    fallback_used, report_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    schema_version = excluded.schema_version,
                    provider = excluded.provider,
                    model = excluded.model,
                    summary = excluded.summary,
                    report_text = excluded.report_text,
                    ollama_report = excluded.ollama_report,
                    ollama_error = excluded.ollama_error,
                    fallback_used = excluded.fallback_used,
                    report_json = excluded.report_json
                """,
                (
                    report_id,
                    job_id,
                    str(agent_payload.get("schema_version", "1.0.0")),
                    str(agent_payload.get("provider", "local-rules")),
                    agent_payload.get("model"),
                    str(agent_payload.get("summary", "")),
                    str(agent_payload.get("report", "")),
                    agent_payload.get("ollama_report"),
                    agent_payload.get("ollama_error"),
                    1 if fallback.get("used") else 0,
                    json.dumps(agent_payload),
                    now,
                ),
            )
            row = conn.execute("SELECT id FROM reports WHERE job_id = ?", (job_id,)).fetchone()
            return str(row["id"]) if row else report_id

    def get_report(self, job_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM reports WHERE job_id = ?", (job_id,)).fetchone()
            if row is None:
                return None
            data = dict(row)
            data["payload"] = json.loads(data["report_json"])
            return data

    def list_reports(self, *, limit: int = 50) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT r.*, j.match_id, j.project_id, m.title AS match_title,
                       v.filename AS video_filename, j.created_at AS job_created_at
                FROM reports r
                JOIN analysis_jobs j ON j.id = r.job_id
                JOIN matches m ON m.id = j.match_id
                JOIN videos v ON v.id = j.video_id
                ORDER BY r.created_at DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
            return [dict(r) for r in rows]

    def register_artifact(self, job_id: str, kind: str, file_path: str | Path) -> None:
        target = Path(file_path)
        size_bytes = target.stat().st_size if target.exists() and target.is_file() else 0
        now = utc_now_iso()
        artifact_id = _short_id("art")
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO artifacts (id, job_id, kind, file_path, size_bytes, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id, kind) DO UPDATE SET
                    file_path = excluded.file_path,
                    size_bytes = excluded.size_bytes
                """,
                (artifact_id, job_id, kind, str(target), int(size_bytes), now),
            )

    def list_artifacts(self, job_id: str) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM artifacts WHERE job_id = ? ORDER BY kind ASC",
                (job_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def save_candidate_highlights(self, job_id: str, highlights: list[dict[str, Any]]) -> None:
        now = utc_now_iso()
        with self._connection() as conn:
            conn.execute("DELETE FROM candidate_highlights WHERE job_id = ?", (job_id,))
            for rank, item in enumerate(highlights, start=1):
                conn.execute(
                    """
                    INSERT INTO candidate_highlights (
                        id, job_id, rank, track_id, movement_pixels, reason, review_status,
                        title, start_seconds, end_seconds, start_frame, end_frame, peak_frame,
                        window_movement_pixels, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 'pending_review', ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        _short_id("hl"),
                        job_id,
                        rank,
                        int(item["track_id"]),
                        float(item["movement_pixels"]),
                        str(item["reason"]),
                        str(item.get("title") or f"Candidate movement moment #{rank} (Track #{int(item['track_id'])})"),
                        item.get("start_seconds"),
                        item.get("end_seconds"),
                        item.get("start_frame"),
                        item.get("end_frame"),
                        item.get("peak_frame"),
                        item.get("window_movement_pixels"),
                        now,
                    ),
                )

    def get_highlight(self, highlight_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            return _row_to_dict(
                conn.execute("SELECT * FROM candidate_highlights WHERE id = ?", (highlight_id,)).fetchone()
            )

    def update_highlight_review(
        self,
        highlight_id: str,
        *,
        review_status: str | None = None,
        review_note: str | None = None,
        title: str | None = None,
    ) -> dict[str, Any]:
        """Persist a human review decision, note, or title for a candidate highlight."""
        if review_status is not None and review_status not in HIGHLIGHT_REVIEW_STATUSES:
            raise StorageError(
                f"Invalid highlight review status: {review_status!r}.",
                hint=f"Use one of: {', '.join(HIGHLIGHT_REVIEW_STATUSES)}.",
            )
        now = utc_now_iso()
        with self._connection() as conn:
            existing = conn.execute("SELECT * FROM candidate_highlights WHERE id = ?", (highlight_id,)).fetchone()
            if existing is None:
                raise StorageError(f"Candidate highlight '{highlight_id}' was not found.")
            new_status = review_status if review_status is not None else existing["review_status"]
            reviewed_at = existing["reviewed_at"]
            if review_status is not None:
                reviewed_at = None if review_status == "pending_review" else now
            new_note = review_note if review_note is not None else existing["review_note"]
            new_title = title.strip() if title is not None else (existing["title"] or "")
            conn.execute(
                """
                UPDATE candidate_highlights
                SET review_status = ?,
                    review_note = ?,
                    title = ?,
                    reviewed_at = ?
                WHERE id = ?
                """,
                (new_status, new_note, new_title, reviewed_at, highlight_id),
            )
            row = conn.execute("SELECT * FROM candidate_highlights WHERE id = ?", (highlight_id,)).fetchone()
            assert row is not None
            return dict(row)

    def update_highlight_timing(self, highlight_id: str, window: dict[str, Any]) -> None:
        """Backfill timestamp window fields for a highlight (e.g. jobs created before schema v2)."""
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE candidate_highlights
                SET start_seconds = ?, end_seconds = ?, start_frame = ?,
                    end_frame = ?, peak_frame = ?, window_movement_pixels = ?
                WHERE id = ?
                """,
                (
                    window.get("start_seconds"),
                    window.get("end_seconds"),
                    window.get("start_frame"),
                    window.get("end_frame"),
                    window.get("peak_frame"),
                    window.get("window_movement_pixels"),
                    highlight_id,
                ),
            )

    def list_candidate_highlights(self, job_id: str) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM candidate_highlights WHERE job_id = ? ORDER BY rank ASC",
                (job_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_last_successful_job(
        self,
        *,
        exclude_job_id: str | None = None,
        match_id: str | None = None,
    ) -> dict[str, Any] | None:
        clauses = ["j.status = 'completed'"]
        params: list[Any] = []
        if exclude_job_id:
            clauses.append("j.id != ?")
            params.append(exclude_job_id)
        if match_id:
            clauses.append("j.match_id = ?")
            params.append(match_id)

        where_sql = " AND ".join(clauses)
        with self._connection() as conn:
            row = conn.execute(
                f"""
                SELECT j.*, m.title AS match_title, p.name AS project_name,
                       v.filename AS video_filename, pc.profile_name AS profile_name
                FROM analysis_jobs j
                JOIN matches m ON m.id = j.match_id
                JOIN projects p ON p.id = j.project_id
                JOIN videos v ON v.id = j.video_id
                JOIN processing_configurations pc ON pc.id = j.config_id
                WHERE {where_sql}
                ORDER BY COALESCE(j.completed_at, j.created_at) DESC
                LIMIT 1
                """,
                params,
            ).fetchone()
            return _row_to_dict(row)

    def get_job_view(self, job_id: str) -> dict[str, Any] | None:
        """Return a complete view for a job while enforcing strict stale-result isolation."""
        job = self.get_job(job_id)
        if job is None:
            return None

        match = self.get_match(job["match_id"])
        project = self.get_project(job["project_id"])
        video = self.get_video(job["video_id"])
        events = self.list_job_events(job_id)
        artifacts = self.list_artifacts(job_id)

        # Strict stale-result guard: only completed jobs expose result/report/highlights.
        is_completed = job["status"] == "completed"
        result = self.get_analysis_result(job_id) if is_completed else None
        report = self.get_report(job_id) if is_completed else None
        highlights = self.list_candidate_highlights(job_id) if is_completed else []

        previous_successful_job = (
            None
            if is_completed
            else self.get_last_successful_job(exclude_job_id=job_id)
        )

        return {
            "job": job,
            "project": project,
            "match": match,
            "video": video,
            "result": result,
            "report": report,
            "artifacts": artifacts,
            "highlights": highlights,
            "events": events,
            "previous_successful_job": previous_successful_job,
        }

    # ------------------------------------------------------------------
    # Persistent application settings
    # ------------------------------------------------------------------
    def get_settings(self) -> dict[str, Any]:
        merged = dict(DEFAULT_APP_SETTINGS)
        with self._connection() as conn:
            rows = conn.execute("SELECT key, value_json FROM app_settings").fetchall()
            for row in rows:
                merged[str(row["key"])] = json.loads(row["value_json"])
        return merged

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        now = utc_now_iso()
        with self._connection() as conn:
            for key, value in updates.items():
                conn.execute(
                    """
                    INSERT INTO app_settings (key, value_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = excluded.updated_at
                    """,
                    (str(key), json.dumps(value), now),
                )
        return self.get_settings()
