# PitchLine — Project Handoff

## Project
PitchLine is a local-first football match analysis and automation platform. It turns recorded match footage into structured, explainable football intelligence with SQLite persistence, local background processing, predictable artifact directories, and a multi-page Streamlit workspace.

## Feature Summary (read this first; open code only for the files a task names)

**Stack:** Python 3 (`pitchline/`), FastAPI (`pitchline/api.py`), React+TS+Vite (`frontend/src/`, built to `frontend/dist/`), SQLite (`runtime/pitchline.db`), YOLO `yolo11s.pt` @960px (COCO; chosen by benchmark: ~2x ball recall of yolo11n, ~170 ms/frame CPU). Tests: `pytest -q` (76 pass), `cd frontend; npx vitest run` (7 pass). Frontend check: `npx tsc -b; npm run build`.

**Data flow:** video → `video.process_video_with_config` (YOLO + ByteTrack + shirt colour + camera motion) → `tracking.json` → `metrics_engine.calculate_metrics` (+ `metrics.tactical` summary) → `metrics.json` → `agents_engine` (rules / optional Ollama) → `agent_results.json`. Orchestrated by `pipeline.PitchLineService.run`; jobs run as subprocess `python -m pitchline.worker`. API recomputes analytics from `tracking.json` on request.

| # | Feature | Status | Entry point(s) |
|---|---|---|---|
| 1 | Detection (players, ball) | done | `video.py` (COCO `person`=0, `sports ball`=32; no referee class) |
| 2 | Tracking (persistent IDs) | done | `video.py`: players = BoT-SORT + camera-motion comp. + GIoU (`frame_rate=fps/detect_every`; benchmark: 96→21 IDs, 0 team mix-ups at every-5 sampling); ball = ByteTrack + `select_ball` (one ball/frame, rejects weak far jumps) |
| 2b | Boxes stay on players | done | preview video: skipped frames buffered and drawn with `interpolate_detections`; web player: `interpolateOverlay` per presented video frame (`requestVideoFrameCallback`) in `VideoReviewPlayer.tsx` |
| 3 | Team split (K-means shirt colour, referee→"other") | done | `tactics.extract_jersey_color`, `estimate_grass_color`, `assign_teams` |
| 4 | Camera-motion compensation | done | `tactics.CameraMotionEstimator` (LK optical flow + RANSAC affine) |
| 4 | Pixel→pitch metres | done (approx by default) | `tactics.PitchTransform`: `homography` if `pitch_calibration` given, else `approximate` (player height 1.8 m, 35° FOV) |
| 5 | Speed & distance (m, km/h) | done | `tactics.compute_physical_metrics` |
| 5 | Ball possession | done | `tactics.compute_possession` (nearest player ≤1 body height, carry-forward) |
| 6 | Pitch control (Voronoi) | done | `tactics.compute_pitch_control` (3 m grid); live per-frame Voronoi drawn client-side |
| 6 | Team heatmaps on pitch | done | `tactics.compute_team_heatmaps` (5 m grid) |
| 7 | Tactical radar + stats UI | done | `frontend/src/components/tabs/TacticsTab.tsx` (tab key `tactics`) |
| – | Pixel heatmap, highlights review, evidence timeline, reports, Ask-AI chat, exports | done (pre-existing) | `analytics.py`, `review.py`, `api.py`, other tabs |
| – | Calibration entry in UI | **missing** | only CLI `main.py --calibration points.json` |
| – | Football-specific detector / pitch keypoint model | **missing** | would replace approximate mapping and improve ball recall |

**Tracking record shape** (`tracking.json` → `records[]`, one per sampled frame):
`{frame, timestamp_seconds, camera: [[a,b,tx],[c,d,ty]] (current px → segment reference px), camera_segment: int (increments on hard cut), players: [{track_id, x, y, width, height, confidence, color: [r,g,b]|null}], ball: [{track_id, x, y, width, height, confidence}]}`. `x,y` = box top-left in image px. Old jobs lack `camera`/`color` → tactics degrade with warnings (re-run fixes).

**Tactics API:** `GET /api/jobs/{id}/tactics` → `{teams, mapping, physical{players,teams}, possession{percent,timeline}, pitch_control{percent,team_a_share}, heatmaps, warnings, radar_frames[{timestamp_seconds, segment, players[{track_id,team,x,y}], ball}]}` (pitch coords: x 0–105 along length, y 0–68 across; team 0/1, -1 other). Cached per job by tracking-file mtime in `api.create_app`. `/tracking/overlays` players also carry `team`. TS types: `TacticsResponse` in `frontend/src/types/api.ts`; hook `useTactics`.

**Where to change what:**
- Team clustering / colour sampling → `tactics.py` §1 (Team A = lighter kit, `OTHER_TEAM=-1`).
- Mapping accuracy / calibration → `tactics.py` §2 + `config.ProcessingConfig.pitch_calibration` (validated by `tactics.validate_calibration`; ≥4 `{pixel:[x,y], pitch:[x_m,y_m]}` on first analysed frame).
- Speed thresholds → constants `MAX_HUMAN_SPEED_MPS=12`, `SMOOTHING_WINDOW_S=0.6`, `TOP_SPEED_WINDOW_S=1.0`, `MAX_GAP_S=1.5`.
- Add a field to a job → `config.py` (field + `validate` + `to_dict`), `api.CreateJobRequest`, `jobs.create_job`.
- New workspace tab → `frontend/src/pages/AnalysisWorkspacePage.tsx` (`TabKey`, `TABS`, render switch).
- Tests for tactics → `tests/test_tactics.py` (synthetic helpers `_player`, `_tracking`, `_positions`).

**Profiles (`jobs.PROCESSING_PROFILES`):** quick = every 5 @640, balanced = every 5 @960 (default), detailed = every 2 @960 (every 1 benchmarked no better).

**Conventions / invariants:** tactics code is pure (no I/O, deterministic); tactical failures must never break core metrics (wrapped in try in `metrics_engine`); tactical warnings live in `metrics.tactical.warnings`, not top-level `warnings` (a test asserts this); non-completed jobs never show another job's results; API redacts filesystem paths; keep legacy top-level JSON keys. After frontend edits, run `npm run build` (desktop app serves `frontend/dist`). Don't use the real `runtime/pitchline.db` for experiments: `create_app(db_path=..., runtime_dir=...)` accepts temp paths.

## Architecture & Module Layout

### Core Processing & Persistence Package (`pitchline/`)
- [pitchline/__init__.py](./pitchline/__init__.py): package exports and version constants (`PIPELINE_VERSION = "0.2.0"`, schema versions `"1.0.0"`).
- [pitchline/config.py](./pitchline/config.py): typed `ProcessingConfig` dataclass with strict validation (no silent mutation) and compute device resolution (`auto`, `cpu`, `mps`, `cuda`).
- [pitchline/exceptions.py](./pitchline/exceptions.py): explicit actionable exception hierarchy (`PitchLineError`, `ConfigValidationError`, `InputVideoError`, `ModelLoadError`, `VideoDecodeError`, `OutputWriteError`, `ProcessingCancelledError`, `ReportGenerationError`, `StorageError`).
- [pitchline/schemas.py](./pitchline/schemas.py): versioned `1.0.0` JSON builders for tracking, metrics, and agent outputs (retaining legacy top-level keys) and atomic UTF-8 JSON persistence (`write_json_atomic`).
- [pitchline/progress.py](./pitchline/progress.py): `PipelineStage`, `ProgressEvent`, `ProgressCallback`, `CancelCheck`, and `ProgressTracker`.
- [pitchline/logging_utils.py](./pitchline/logging_utils.py): structured stderr logging (`run_id`, `stage`, `input_path`, `model_path`, `elapsed_s`, warnings, errors).
- [pitchline/video.py](./pitchline/video.py): YOLO detection (COCO `person` and `sports ball`), independent player/ball `ByteTrackTracker` tracking, Supervision rendering, progress callbacks, and cooperative cancellation checks.
- [pitchline/metrics_engine.py](./pitchline/metrics_engine.py): structured metrics calculation from versioned or legacy tracking JSON, warnings, and limitations.
- [pitchline/agents_engine.py](./pitchline/agents_engine.py): deterministic Match Analysis and Highlights & Report agents plus optional metrics-only Ollama reporting (`http://localhost:11434/api/generate`) with automatic `local-rules-fallback`.
- [pitchline/pipeline.py](./pitchline/pipeline.py): reusable `PitchLineService`, `PipelineResult`, and `run_pipeline()` orchestrator.
- [pitchline/db.py](./pitchline/db.py): SQLite connection helper (WAL mode, foreign keys, `busy_timeout=5000`) and versioned migrations (`SCHEMA_VERSION = 3`) stored in `runtime/pitchline.db`.
- [pitchline/api.py](./pitchline/api.py): FastAPI REST & media streaming backend (`/api/health`, `/api/videos/local`, `/api/jobs`, `/api/jobs/upload`, `/api/jobs/{id}`, `/cancel`, `/rerun`, `/analysis`, `/tracking/overlays`, `/tracking/frames`, `/raw`, `/highlights/{id}`, `/media/*`, `/exports/*`) with filesystem path redaction and stale-result guards.
- [pitchline/analytics.py](./pitchline/analytics.py): pure analytics computation from persisted `tracking.json` (track positions, movement ranking, spatial heatmap grid binning, activity timeline, sliding-window highlight timing, and OpenCV frame decoding/annotation in image pixels).
- [pitchline/tactics.py](./pitchline/tactics.py): tactical analytics, pure functions of `tracking.json`: shirt-colour sampling (grass-masked per frame) + 2-means team split with referee/other outliers (`assign_teams`), optical-flow camera-motion compensation (`CameraMotionEstimator`, stored per record as `camera` affine + `camera_segment`), pixel→pitch-metre mapping (`PitchTransform`: true homography from `pitch_calibration`, else approximate pinhole model from player heights), speed/distance (`compute_physical_metrics`), nearest-player possession (`compute_possession`), Voronoi pitch control and team heatmaps. Summary is stored in `metrics.json` under `metrics.tactical`; full data served by `GET /api/jobs/{id}/tactics`.
- [pitchline/review.py](./pitchline/review.py): `HighlightReviewService`, timestamp backfill (`ensure_timing`), `highlights/review.json` export, and `load_completed_tracking` stale-result guard.
- [pitchline/repository.py](./pitchline/repository.py): `PitchLineRepository` managing `projects`, `matches`, `videos`, `processing_configurations`, `analysis_jobs`, `job_events`, `analysis_results`, `reports`, `artifacts`, `candidate_highlights`, and `app_settings`, plus stale-result-safe `get_job_view()`.
- [pitchline/artifacts.py](./pitchline/artifacts.py): `ArtifactService` organizing outputs under `runtime/projects/<project-id>/matches/<match-id>/jobs/<job-id>/` (`tracking.json`, `metrics.json`, `agent_results.json`, `preview.mp4`, `reports/`, `highlights/`), staged uploads, storage summaries, Markdown report exports, and opt-in cleanup.
- [pitchline/worker.py](./pitchline/worker.py): standalone background worker process (`python -m pitchline.worker --db <path> --job-id <id>`) executing `PitchLineService`, writing throttled progress/events to SQLite, checking `.cancel` + DB cancellation flags, and finalizing results only on completion.
- [pitchline/jobs.py](./pitchline/jobs.py): `JobManager` (`create_job`, `queue_job`, `start_job`, `submit_job`, `cancel_job`, `get_job_status`, `get_job_view`, `list_jobs`, `recover_interrupted_jobs`), processing profiles (`quick`, `balanced`, `detailed`, `custom`), workload estimation, PID liveness checks, and model/Ollama/video diagnostics.

### React + TypeScript + Vite Frontend (`frontend/`)
- [frontend/src/index.css](./frontend/src/index.css): tactics-room design system tokens (`#F5F7F5` / `#FFFFFF` / `#FAFCFA`, `#D9E2DC` hairlines, `#17231E` / `#53625A` / `#7A8780` inks, `#176B4D` pitch-green accent, `IBM Plex Sans` + `JetBrains Mono` tabular numerals, 4px spacing grid, responsive collapse, `prefers-reduced-motion`).
- [frontend/src/components/AppShell.tsx](./frontend/src/components/AppShell.tsx): 248px sidebar workstation navigation (`Home`, `New analysis`, `Recent analyses`, `Reports`, `Highlights`, `Players`, `Events`, `Video & timeline`, `Settings`) with `PitchLineLogo` and responsive mobile drawer.
- `frontend/src/components/ui/`: standardized primitives (`Button`, `Badge`, `Card`, `ConfirmDialog`, `DropdownMenu`, `EmptyState`, `PitchLineLogo`, `Skeleton`, `Toast`, `UploadDropzone`, `motionTokens`, `preferences`).
- `frontend/src/pages/`: `HomePage.tsx`, `NewAnalysisPage.tsx` (4-step guided flow + drag-and-drop), `RecentAnalysesPage.tsx`, `JobProgressPage.tsx`, `AnalysisWorkspacePage.tsx`, `SettingsPage.tsx`.
- [frontend/src/components/VideoReviewPlayer.tsx](./frontend/src/components/VideoReviewPlayer.tsx): HTML5 video review player (play/pause, seek, speed, fullscreen, `-1f`/`+1f` step, keyboard shortcuts, original vs preview switch, and synced `<canvas>` track/ball/confidence overlays).
- [frontend/src/components/EvidenceTimeline.tsx](./frontend/src/components/EvidenceTimeline.tsx): pitch-line evidence rail with center-circle motif, live playhead needle, filterable keyboard-accessible markers, and evidence detail panel.
- `frontend/src/components/tabs/`: `OverviewTab.tsx`, `TacticsTab.tsx` (possession/pitch-control/distance/top-speed tiles, bird's-eye tactical radar synced to the video with live or average Voronoi control, per-team pitch heatmaps, speed & distance table), `PlayersTab.tsx`, `BallTab.tsx`, `EventsTab.tsx`, `HighlightsTab.tsx`, `ReportsTab.tsx` (visual separation of measured facts vs generated interpretation), `RawDataTab.tsx`.

### Legacy Streamlit UI (`pitchline/ui/` & `app.py`)
- [app.py](./app.py): multi-page Streamlit shell using `st.navigation` with a flat geometric PitchLine SVG mark and quiet tactics-room styling.
- [pitchline/ui/theme.py](./pitchline/ui/theme.py): warm neutral/graphite stylesheet, 4px spacing grid, accessible focus outlines, flat SVG mark, and status badges.
- [pitchline/ui/state.py](./pitchline/ui/state.py): SQLite-first resource bootstrap, startup recovery of interrupted jobs, and `?job=<id>` query-param synchronization for browser refresh recovery.
- [pitchline/ui/pages/home.py](./pitchline/ui/pages/home.py): Home overview, readiness, storage usage, last successful analysis, and recent job history.
- [pitchline/ui/pages/new_analysis.py](./pitchline/ui/pages/new_analysis.py): video upload/local picker, metadata preview, profiles, advanced settings, workload estimate, and job launch.
- [pitchline/ui/pages/processing.py](./pitchline/ui/pages/processing.py): live SQLite-polled stage/progress/frames/ETA, event log, cancellation button, and explicit failure/cancelled/interrupted states.
- [pitchline/ui/pages/workspace.py](./pitchline/ui/pages/workspace.py): 6-section Analysis workspace (`Overview`, `Trajectories`, `Heatmap`, `Timeline`, `Highlight review`, `Frame inspector`) with interactive Altair charts, timestamped approve/dismiss/reset highlight review, sampled frame + clip playback inspection, and strict stale-result isolation.
- [pitchline/ui/pages/reports.py](./pitchline/ui/pages/reports.py): deterministic & optional Ollama reports, provider/model/fallback status, reviewed candidate highlights table, JSON downloads, and Markdown export.
- [pitchline/ui/pages/settings.py](./pitchline/ui/pages/settings.py): persistent SQLite settings and live model/Ollama/storage diagnostics.

### CLI Entrypoints & Tests
- [main.py](./main.py), [metrics.py](./metrics.py), [agents.py](./agents.py): preserved CLI entrypoints and backwards-compatible Python wrappers.
- [tests/](./tests/): pytest suite covering config validation, metrics, deterministic/Ollama-fallback agents, pipeline orchestration, SQLite schema/repository, artifacts, job lifecycle, cancellation, interrupted-job recovery, stale-result prevention, and UI constraints.

## SQLite Database Schema (`SCHEMA_VERSION = 3`)
Stored in `runtime/pitchline.db` (paths and metadata only; raw video files are never stored in SQLite):
- `schema_migrations` (`version`, `applied_at`)
- `projects` (`id`, `name`, `description`, `created_at`, `updated_at`)
- `matches` (`id`, `project_id`, `title`, `competition`, `match_date`, `notes`, `created_at`)
- `videos` (`id`, `match_id`, `file_path`, `filename`, `source_type`, `size_bytes`, `fps`, `width`, `height`, `total_frames`, `duration_seconds`, `created_at`)
- `processing_configurations` (`id`, `profile_name`, `config_json`, `created_at`)
- `analysis_jobs` (`id`, `project_id`, `match_id`, `video_id`, `config_id`, `input_video_path`, `status`, `progress`, `current_stage`, `frames_processed`, `total_frames`, `elapsed_seconds`, `eta_seconds`, `worker_pid`, `cancel_requested`, `error_type`, `error_message`, `job_dir`, `tracking_output_path`, `metrics_output_path`, `agent_output_path`, `preview_output_path`, `created_at`, `started_at`, `completed_at`, `updated_at`)
- `job_events` (`id`, `job_id`, `timestamp`, `level`, `stage`, `message`)
- `candidate_highlights` (`id`, `job_id`, `rank`, `title`, `track_id`, `movement_pixels`, `reason`, `review_status`, `start_seconds`, `end_seconds`, `start_frame`, `end_frame`, `peak_frame`, `window_movement_pixels`, `review_note`, `reviewed_at`, `created_at`)
- `analysis_results`, `reports`, `artifacts`, `app_settings`

## Job Lifecycle & Recovery
1. `create_job` creates project/match/video/config rows, prepares `runtime/projects/<project-id>/matches/<match-id>/jobs/<job-id>/`, and inserts a `queued` job.
2. `start_job` spawns `python -m pitchline.worker --db <db> --job-id <id>` as a detached local process and records `worker_pid`.
3. The worker marks `running`, streams throttled progress updates + stage events to SQLite, and checks `.cancel` + `cancel_requested` between frames, between stages, and before final writes.
4. Only on true completion are `analysis_results`, `reports`, `candidate_highlights`, and `artifacts` persisted and the job marked `completed`.
5. On startup, `JobManager.recover_interrupted_jobs()` marks any `running` job whose worker PID is dead as `interrupted`.
6. Non-completed jobs (`queued`, `running`, `failed`, `cancelled`, `interrupted`) never display another job's metrics as their own; any prior completed job is shown only via an explicitly labelled separate-job link.

## Commands

### One-click Windows Desktop App (no commands needed day-to-day)
- **Launch:** Double-click `PitchLine` on the Windows Desktop (`%USERPROFILE%\Desktop\PitchLine.lnk`) or inside this repository (`PitchLine.lnk`).
- **What starts automatically:** `pythonw.exe -m pitchline.desktop` initializes SQLite (`runtime/pitchline.db`), ensures `ollama serve` is running silently when installed, starts FastAPI (`pitchline.api:app` serving the built React bundle from `frontend/dist/`) on `http://127.0.0.1:8765`, and opens a dedicated Edge/Chrome app window. Closing the window cleanly shuts down the local FastAPI server.
- **Re-install shortcuts or rebuild frontend UI (only needed after editing frontend files):**
```powershell
Set-Location "frontend"; npm run build; Set-Location ..
python scripts/install_desktop_shortcut.py
python -m pitchline.desktop --check-only
```

### Run the automated test suite
```powershell
pytest -v
```

### Run the FastAPI + React/Vite application
```powershell
# Terminal 1: FastAPI backend
uvicorn pitchline.api:app --reload --port 8000

# Terminal 2: React + Vite frontend
Set-Location "frontend"
npm run dev
```
Then open `http://localhost:5173`.

### Run the Streamlit application (still preserved)
```powershell
pip install -r requirements.txt
streamlit run app.py
```

### Run the CLI pipeline directly
```powershell
python main.py match_video.mp4 --analysis-only --max-seconds 10
python metrics.py tracking_data.json -o match_metrics.json
python agents.py match_metrics.json -o agent_results.json
```

## Known Limitations
- Detection uses generic COCO `person` and `sports ball` weights (`yolo11n.pt`), so small or occluded balls can yield zero detections — this also limits possession accuracy (possession carries forward between frames where a player clearly controls the ball).
- Track IDs are temporary visual trajectories, not player identities.
- Teams come from shirt-colour K-means; goalkeepers and referees usually land in "other". Similar kit colours will cluster poorly.
- Without `pitch_calibration` (CLI `--calibration file.json`), pitch mapping is approximate (player height ≈ 1.8 m, assumed 35° lens) and camera-relative; metres/speeds are estimates. Movement is not measured across hard camera cuts. Jobs analysed before this change have no camera data or shirt colours: re-run them.
- Shots, goals, and fouls are not inferred; candidate highlights require manual review.
- `Settings` updates `output_dir` in SQLite; changing `output_dir` applies cleanly after restarting the Streamlit server (`@st.cache_resource` caches the active `ArtifactService` root).

## Recommended Next Step
**Automatic calibration:** add a pitch-keypoint model (or a UI to click 4 pitch markings on the first frame and send `pitch_calibration` with the job) so every run gets a true homography. Also: evaluate football-fine-tuned YOLO weights for higher ball recall and add benchmark evaluation across diverse match angles.
