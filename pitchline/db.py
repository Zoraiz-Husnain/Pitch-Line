"""SQLite connection management and versioned schema migrations for PitchLine."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from pitchline.exceptions import StorageError
from pitchline.schemas import utc_now_iso

DEFAULT_DB_PATH = Path("runtime") / "pitchline.db"
SCHEMA_VERSION = 3

_MIGRATION_V1 = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS matches (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    competition TEXT NOT NULL DEFAULT '',
    match_date TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS videos (
    id TEXT PRIMARY KEY,
    match_id TEXT NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    file_path TEXT NOT NULL,
    filename TEXT NOT NULL,
    source_type TEXT NOT NULL DEFAULT 'local',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    fps REAL,
    width INTEGER,
    height INTEGER,
    total_frames INTEGER,
    duration_seconds REAL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS processing_configurations (
    id TEXT PRIMARY KEY,
    profile_name TEXT NOT NULL,
    config_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analysis_jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    match_id TEXT NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
    config_id TEXT NOT NULL REFERENCES processing_configurations(id) ON DELETE CASCADE,
    input_video_path TEXT NOT NULL,
    status TEXT NOT NULL,
    progress REAL NOT NULL DEFAULT 0.0,
    current_stage TEXT NOT NULL DEFAULT 'queued',
    frames_processed INTEGER NOT NULL DEFAULT 0,
    total_frames INTEGER NOT NULL DEFAULT 0,
    elapsed_seconds REAL NOT NULL DEFAULT 0.0,
    eta_seconds REAL,
    worker_pid INTEGER,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    error_type TEXT,
    error_message TEXT,
    job_dir TEXT NOT NULL,
    tracking_output_path TEXT,
    metrics_output_path TEXT,
    agent_output_path TEXT,
    preview_output_path TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    timestamp TEXT NOT NULL,
    level TEXT NOT NULL,
    stage TEXT NOT NULL,
    message TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analysis_results (
    job_id TEXT PRIMARY KEY REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    schema_version TEXT NOT NULL,
    duration_seconds REAL NOT NULL,
    frames_analyzed INTEGER NOT NULL,
    detection_interval INTEGER NOT NULL,
    unique_player_tracks INTEGER NOT NULL,
    ball_visibility_percent REAL NOT NULL,
    ball_detections INTEGER NOT NULL,
    ball_average_confidence REAL NOT NULL,
    metrics_json TEXT NOT NULL,
    warnings_json TEXT NOT NULL,
    limitations_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reports (
    id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL UNIQUE REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    schema_version TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT,
    summary TEXT NOT NULL,
    report_text TEXT NOT NULL,
    ollama_report TEXT,
    ollama_error TEXT,
    fallback_used INTEGER NOT NULL DEFAULT 0,
    report_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    file_path TEXT NOT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE(job_id, kind)
);

CREATE TABLE IF NOT EXISTS candidate_highlights (
    id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    rank INTEGER NOT NULL,
    track_id INTEGER NOT NULL,
    movement_pixels REAL NOT NULL,
    reason TEXT NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'pending_review',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_status ON analysis_jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_created ON analysis_jobs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_match ON analysis_jobs(match_id);
CREATE INDEX IF NOT EXISTS idx_events_job_id ON job_events(job_id, id);
CREATE INDEX IF NOT EXISTS idx_artifacts_job_id ON artifacts(job_id);
CREATE INDEX IF NOT EXISTS idx_highlights_job_id ON candidate_highlights(job_id, rank);
"""

# v2: timestamped candidate highlight review (approve/dismiss) fields.
_MIGRATION_V2 = """
ALTER TABLE candidate_highlights ADD COLUMN start_seconds REAL;
ALTER TABLE candidate_highlights ADD COLUMN end_seconds REAL;
ALTER TABLE candidate_highlights ADD COLUMN start_frame INTEGER;
ALTER TABLE candidate_highlights ADD COLUMN end_frame INTEGER;
ALTER TABLE candidate_highlights ADD COLUMN peak_frame INTEGER;
ALTER TABLE candidate_highlights ADD COLUMN window_movement_pixels REAL;
ALTER TABLE candidate_highlights ADD COLUMN review_note TEXT NOT NULL DEFAULT '';
ALTER TABLE candidate_highlights ADD COLUMN reviewed_at TEXT;
CREATE INDEX IF NOT EXISTS idx_highlights_review ON candidate_highlights(job_id, review_status);
"""

# v3: custom title for candidate movement moments.
_MIGRATION_V3 = """
ALTER TABLE candidate_highlights ADD COLUMN title TEXT NOT NULL DEFAULT '';
"""

MIGRATIONS: dict[int, str] = {
    1: _MIGRATION_V1,
    2: _MIGRATION_V2,
    3: _MIGRATION_V3,
}


def connect_db(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a configured SQLite connection with WAL mode and foreign keys enabled."""
    target = Path(db_path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(target), timeout=5.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn
    except (OSError, sqlite3.Error) as exc:
        raise StorageError(
            f"Failed to connect to SQLite database '{target}': {exc}",
            hint="Verify the runtime directory is writable.",
        ) from exc


def init_db(db_path: str | Path = DEFAULT_DB_PATH) -> int:
    """Apply pending SQLite migrations and return the current schema version."""
    conn = connect_db(db_path)
    try:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL
                );
                """
            )
            rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
            applied = {int(row["version"]) for row in rows}
            for version in sorted(MIGRATIONS):
                if version in applied:
                    continue
                conn.executescript(MIGRATIONS[version])
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (version, utc_now_iso()),
                )
        row = conn.execute("SELECT COALESCE(MAX(version), 0) AS version FROM schema_migrations").fetchone()
        return int(row["version"]) if row is not None else 0
    except sqlite3.Error as exc:
        raise StorageError(
            f"Failed to initialize SQLite schema at '{db_path}': {exc}",
            hint="Ensure the SQLite database file is not corrupted.",
        ) from exc
    finally:
        conn.close()


def get_schema_version(db_path: str | Path = DEFAULT_DB_PATH) -> int:
    """Return the highest applied migration version for the SQLite database."""
    conn = connect_db(db_path)
    try:
        row = conn.execute("SELECT COALESCE(MAX(version), 0) AS version FROM schema_migrations").fetchone()
        return int(row["version"]) if row is not None else 0
    except sqlite3.Error as exc:
        raise StorageError(f"Failed reading schema version from '{db_path}': {exc}") from exc
    finally:
        conn.close()
