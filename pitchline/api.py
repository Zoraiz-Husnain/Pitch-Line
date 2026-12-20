"""FastAPI backend for PitchLine's persistent local analysis workspace."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from pitchline.agents_engine import answer_match_question
from pitchline.analytics import (
    build_ball_summary,
    build_evidence_events,
    build_heatmap,
    build_overlay_frames,
    build_positions,
    build_timeline,
    build_timeline_markers,
    build_track_explorer,
    get_video_dimensions,
    load_tracking_file,
    rank_tracks_by_movement,
)
from pitchline.artifacts import ArtifactService
from pitchline.config import (
    DEFAULT_BALL_CONFIDENCE,
    DEFAULT_MODEL_PATH,
    DEFAULT_OLLAMA_BASE_URL,
    DEFAULT_OLLAMA_MODEL,
)
from pitchline.db import DEFAULT_DB_PATH, SCHEMA_VERSION
from pitchline.exceptions import PitchLineError
from pitchline.jobs import (
    PROCESSING_PROFILES,
    check_model_readiness,
    check_ollama_availability,
    list_local_videos,
    probe_video_metadata,
)
from pitchline.repository import HIGHLIGHT_REVIEW_STATUSES, PitchLineRepository
from pitchline.review import HighlightReviewService
from pitchline.schemas import PIPELINE_VERSION
from pitchline.tactics import compute_tactical_analysis


class CreateJobRequest(BaseModel):
    video_name: str = Field(..., min_length=1)
    match_title: str = ""
    profile_name: str = "balanced"
    max_seconds: float | None = Field(default=30.0, gt=0, le=3600)
    analysis_only: bool = True
    preview_max_seconds: float | None = Field(default=10.0, gt=0, le=300)
    detect_every: int | None = Field(default=None, ge=1, le=60)
    image_size: int | None = Field(default=None, ge=160, le=1920)
    confidence: float | None = Field(default=None, gt=0.0, le=1.0)
    ball_confidence: float | None = Field(default=None, gt=0.0, le=1.0)
    iou_threshold: float | None = Field(default=None, gt=0.0, le=1.0)
    use_ollama: bool = False
    ollama_model: str = "qwen2.5:0.5b"
    device: str = "auto"


class HighlightUpdateRequest(BaseModel):
    review_status: str | None = None
    review_note: str | None = None
    title: str | None = None


class ChatMessage(BaseModel):
    role: str
    content: str


class MatchChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1500)
    model: str | None = None
    history: list[ChatMessage] = Field(default_factory=list)


def _sanitize_config(cfg: dict[str, Any]) -> dict[str, Any]:
    """Strip host filesystem directory prefixes from processing config."""
    return {
        "source_video": Path(str(cfg.get("source_video", ""))).name,
        "model_name": Path(str(cfg.get("model_path", DEFAULT_MODEL_PATH))).name,
        "confidence": cfg.get("confidence"),
        "iou_threshold": cfg.get("iou_threshold"),
        "detect_every": cfg.get("detect_every"),
        "image_size": cfg.get("image_size"),
        "max_seconds": cfg.get("max_seconds"),
        "analysis_only": cfg.get("analysis_only"),
        "preview_max_seconds": cfg.get("preview_max_seconds"),
        "device": cfg.get("device"),
        "use_ollama": cfg.get("use_ollama"),
        "ollama_model": cfg.get("ollama_model"),
    }


def _sanitize_job(job: dict[str, Any]) -> dict[str, Any]:
    """Return job summary without exposing raw local filesystem paths."""
    cfg = dict(job.get("config") or {})
    source_exists = bool(job.get("input_video_path")) and Path(str(job["input_video_path"])).is_file()
    preview_raw = job.get("preview_output_path")
    has_preview = bool(preview_raw) and Path(str(preview_raw)).is_file()
    tracking_raw = job.get("tracking_output_path")
    has_tracking = bool(tracking_raw) and Path(str(tracking_raw)).is_file()
    return {
        "id": job["id"],
        "project_id": job["project_id"],
        "project_name": job.get("project_name", "Local Matches"),
        "match_id": job["match_id"],
        "match_title": job.get("match_title") or job.get("video_filename") or job["id"],
        "video_filename": job.get("video_filename") or Path(str(job.get("input_video_path", ""))).name,
        "status": job["status"],
        "progress": float(job.get("progress") or 0.0),
        "current_stage": job.get("current_stage", "queued"),
        "frames_processed": int(job.get("frames_processed") or 0),
        "total_frames": int(job.get("total_frames") or 0),
        "elapsed_seconds": float(job.get("elapsed_seconds") or 0.0),
        "eta_seconds": job.get("eta_seconds"),
        "error_type": job.get("error_type"),
        "error_message": job.get("error_message"),
        "profile_name": job.get("profile_name", "balanced"),
        "model_name": Path(str(cfg.get("model_path", DEFAULT_MODEL_PATH))).name,
        "video_fps": job.get("video_fps"),
        "video_width": job.get("video_width"),
        "video_height": job.get("video_height"),
        "video_duration_seconds": job.get("video_duration_seconds"),
        "created_at": job["created_at"],
        "started_at": job.get("started_at"),
        "completed_at": job.get("completed_at"),
        "has_source_video": source_exists,
        "has_preview": has_preview,
        "has_tracking": has_tracking,
        "config": _sanitize_config(cfg),
    }


def _sanitize_highlight(h: dict[str, Any], job_id: str) -> dict[str, Any]:
    track_id = int(h["track_id"])
    return {
        "id": h["id"],
        "job_id": job_id,
        "rank": int(h["rank"]),
        "title": h.get("title") or f"Candidate movement moment #{h['rank']} (Track #{track_id})",
        "track_id": track_id,
        "related_track_ids": [track_id],
        "movement_pixels": float(h["movement_pixels"]),
        "window_movement_pixels": h.get("window_movement_pixels"),
        "start_seconds": h.get("start_seconds"),
        "end_seconds": h.get("end_seconds"),
        "start_frame": h.get("start_frame"),
        "end_frame": h.get("end_frame"),
        "peak_frame": h.get("peak_frame"),
        "reason": h["reason"],
        "confidence": None,
        "review_status": h["review_status"],
        "review_note": h.get("review_note") or "",
        "reviewed_at": h.get("reviewed_at"),
    }


def create_app(
    *,
    db_path: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    project_root: str | Path | None = None,
    frontend_dist_dir: str | Path | None = None,
) -> FastAPI:
    """Create and configure the PitchLine FastAPI application."""
    from pitchline.jobs import JobManager

    root = Path(project_root) if project_root else Path(__file__).resolve().parent.parent
    resolved_runtime = Path(runtime_dir) if runtime_dir else (root / "runtime")
    resolved_db = Path(db_path) if db_path else (root / DEFAULT_DB_PATH)

    repo = PitchLineRepository(resolved_db)
    artifacts = ArtifactService(resolved_runtime)
    manager = JobManager(repo, artifacts, project_root=root)
    manager.recover_interrupted_jobs()

    api = FastAPI(title="PitchLine API", version=PIPELINE_VERSION)
    api.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8765",
            "http://127.0.0.1:8765",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _resolve_model(settings: dict[str, Any]) -> Path:
        raw = Path(str(settings.get("model_path", DEFAULT_MODEL_PATH)))
        return raw if raw.is_absolute() else (root / raw)

    def _require_job_view(job_id: str) -> dict[str, Any]:
        view = manager.get_job_view(job_id)
        if view is None:
            raise HTTPException(status_code=404, detail={"code": "job_not_found", "message": f"Job '{job_id}' not found."})
        return view

    def _require_completed_tracking(view: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        job = view["job"]
        if job["status"] != "completed" or view["result"] is None:
            prev = view.get("previous_successful_job")
            raise HTTPException(
                status_code=409,
                detail={
                    "code": f"job_{job['status']}",
                    "message": f"Analysis is not available because job status is '{job['status']}'.",
                    "job": _sanitize_job(job),
                    "previous_successful_job": (
                        {
                            "id": prev["id"],
                            "match_title": prev.get("match_title") or prev["id"],
                            "video_filename": prev.get("video_filename"),
                            "completed_at": prev.get("completed_at"),
                        }
                        if prev
                        else None
                    ),
                },
            )
        tracking_path = Path(str(job.get("tracking_output_path") or ""))
        if not tracking_path.is_file():
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "artifact_missing",
                    "message": "Tracking JSON artifact is missing for this completed job.",
                    "job": _sanitize_job(job),
                },
            )
        try:
            tracking = load_tracking_file(tracking_path)
        except PitchLineError as exc:
            raise HTTPException(
                status_code=500,
                detail={"code": "artifact_unreadable", "message": exc.to_user_message()},
            ) from exc
        return job, tracking

    @api.get("/api/health")
    def health() -> dict[str, Any]:
        settings = repo.get_settings()
        model_info = check_model_readiness(_resolve_model(settings))
        ollama_info = check_ollama_availability(str(settings.get("ollama_url", "http://localhost:11434")))
        return {
            "status": "ok",
            "pipeline_version": PIPELINE_VERSION,
            "db_schema_version": SCHEMA_VERSION,
            "model": {"ready": model_info["ready"], "name": Path(model_info["path"]).name, "message": model_info["message"]},
            "ollama": ollama_info,
            "profiles": PROCESSING_PROFILES,
        }

    @api.get("/api/videos/local")
    def local_videos() -> list[dict[str, Any]]:
        items = []
        for path in list_local_videos(root):
            meta = probe_video_metadata(path)
            items.append(
                {
                    "name": path.name,
                    "readable": bool(meta.get("readable")),
                    "fps": meta.get("fps"),
                    "width": meta.get("width"),
                    "height": meta.get("height"),
                    "total_frames": meta.get("total_frames"),
                    "duration_seconds": meta.get("duration_seconds"),
                }
            )
        return items

    @api.get("/api/jobs")
    def list_jobs(limit: int = Query(default=50, ge=1, le=200)) -> list[dict[str, Any]]:
        items = []
        for summary in manager.list_jobs(limit=limit):
            full = manager.get_job_status(summary["id"]) or summary
            items.append(_sanitize_job(full))
        return items

    @api.post("/api/jobs", status_code=201)
    def create_job(req: CreateJobRequest) -> dict[str, Any]:
        video_name = Path(req.video_name).name
        target = root / video_name
        if not target.is_file():
            raise HTTPException(status_code=400, detail={"code": "invalid_video", "message": f"Local video '{video_name}' was not found."})

        profile = PROCESSING_PROFILES.get(req.profile_name, PROCESSING_PROFILES["balanced"])
        settings = repo.get_settings()
        try:
            job = manager.submit_job(
                source_video=target,
                match_title=req.match_title,
                source_type="local",
                profile_name=req.profile_name,
                model_path=_resolve_model(settings),
                confidence=req.confidence if req.confidence is not None else float(profile["confidence"]),
                ball_confidence=(
                    req.ball_confidence
                    if req.ball_confidence is not None
                    else float(profile.get("ball_confidence", DEFAULT_BALL_CONFIDENCE))
                ),
                iou_threshold=req.iou_threshold if req.iou_threshold is not None else float(profile["iou_threshold"]),
                detect_every=req.detect_every if req.detect_every is not None else int(profile["detect_every"]),
                image_size=req.image_size if req.image_size is not None else int(profile["image_size"]),
                max_seconds=req.max_seconds,
                analysis_only=req.analysis_only,
                preview_max_seconds=req.preview_max_seconds,
                device=req.device,
                use_ollama=req.use_ollama,
                ollama_model=req.ollama_model,
                ollama_base_url=str(settings.get("ollama_url", "http://localhost:11434")),
            )
            return _sanitize_job(job)
        except PitchLineError as exc:
            raise HTTPException(status_code=400, detail={"code": type(exc).__name__, "message": exc.to_user_message()}) from exc

    @api.post("/api/jobs/upload", status_code=201)
    async def upload_job(
        file: UploadFile = File(...),
        match_title: str = Form(""),
        profile_name: str = Form("balanced"),
        max_seconds: float = Form(30.0),
        analysis_only: bool = Form(True),
        use_ollama: bool = Form(False),
        ollama_model: str = Form("qwen2.5:0.5b"),
    ) -> dict[str, Any]:
        filename = Path(file.filename or "upload.mp4").name
        if Path(filename).suffix.lower() not in {".mp4", ".mov", ".avi", ".mkv"}:
            raise HTTPException(status_code=400, detail={"code": "unsupported_format", "message": "Supported formats: MP4, MOV, AVI, MKV."})

        raw_bytes = await file.read()
        project = repo.ensure_default_project()
        match = repo.create_match(project["id"], match_title.strip() or Path(filename).stem)
        staged = artifacts.save_uploaded_video(project["id"], match["id"], filename, raw_bytes)
        profile = PROCESSING_PROFILES.get(profile_name, PROCESSING_PROFILES["balanced"])
        settings = repo.get_settings()
        try:
            job = manager.submit_job(
                source_video=staged,
                project_id=project["id"],
                project_name=project["name"],
                match_id=match["id"],
                match_title=match_title,
                source_type="upload",
                profile_name=profile_name,
                model_path=_resolve_model(settings),
                confidence=float(profile["confidence"]),
                ball_confidence=float(profile.get("ball_confidence", DEFAULT_BALL_CONFIDENCE)),
                iou_threshold=float(profile["iou_threshold"]),
                detect_every=int(profile["detect_every"]),
                image_size=int(profile["image_size"]),
                max_seconds=max_seconds,
                analysis_only=analysis_only,
                preview_max_seconds=10.0 if not analysis_only else None,
                device=str(settings.get("device", "auto")),
                use_ollama=use_ollama,
                ollama_model=ollama_model,
                ollama_base_url=str(settings.get("ollama_url", "http://localhost:11434")),
            )
            return _sanitize_job(job)
        except PitchLineError as exc:
            raise HTTPException(status_code=400, detail={"code": type(exc).__name__, "message": exc.to_user_message()}) from exc

    @api.get("/api/jobs/{job_id}")
    def get_job(job_id: str) -> dict[str, Any]:
        view = _require_job_view(job_id)
        job = view["job"]
        prev = view.get("previous_successful_job")
        return {
            "job": _sanitize_job(job),
            "events": [
                {"id": ev["id"], "timestamp": ev["timestamp"], "level": ev["level"], "stage": ev["stage"], "message": ev["message"]}
                for ev in view["events"]
            ],
            "artifacts": [
                {"kind": a["kind"], "filename": Path(a["file_path"]).name, "size_bytes": a["size_bytes"], "created_at": a["created_at"]}
                for a in view["artifacts"]
            ],
            "previous_successful_job": (
                {"id": prev["id"], "match_title": prev.get("match_title") or prev["id"], "video_filename": prev.get("video_filename")}
                if prev
                else None
            ),
        }

    @api.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: str) -> dict[str, Any]:
        if manager.get_job_status(job_id) is None:
            raise HTTPException(status_code=404, detail={"code": "job_not_found", "message": f"Job '{job_id}' not found."})
        return _sanitize_job(manager.cancel_job(job_id))

    @api.post("/api/jobs/{job_id}/rerun", status_code=201)
    def rerun_job(job_id: str) -> dict[str, Any]:
        old = manager.get_job_status(job_id)
        if old is None:
            raise HTTPException(status_code=404, detail={"code": "job_not_found", "message": f"Job '{job_id}' not found."})
        cfg = dict(old.get("config") or {})
        try:
            new_job = manager.submit_job(
                source_video=old["input_video_path"],
                project_id=old["project_id"],
                project_name=old.get("project_name", "Local Matches"),
                match_id=old["match_id"],
                match_title=old.get("match_title"),
                profile_name=old.get("profile_name", "balanced"),
                model_path=cfg.get("model_path", DEFAULT_MODEL_PATH),
                confidence=float(cfg.get("confidence", 0.3)),
                ball_confidence=float(cfg.get("ball_confidence", DEFAULT_BALL_CONFIDENCE)),
                iou_threshold=float(cfg.get("iou_threshold", 0.5)),
                detect_every=int(cfg.get("detect_every", 5)),
                image_size=int(cfg.get("image_size", 640)),
                max_seconds=cfg.get("max_seconds"),
                analysis_only=bool(cfg.get("analysis_only", True)),
                preview_max_seconds=cfg.get("preview_max_seconds"),
                device=str(cfg.get("device", "auto")),
                use_ollama=bool(cfg.get("use_ollama", False)),
                ollama_model=str(cfg.get("ollama_model", "qwen2.5:0.5b")),
            )
            return _sanitize_job(new_job)
        except PitchLineError as exc:
            raise HTTPException(status_code=400, detail={"code": type(exc).__name__, "message": exc.to_user_message()}) from exc

    @api.get("/api/jobs/{job_id}/analysis")
    def get_analysis(job_id: str) -> dict[str, Any]:
        view = _require_job_view(job_id)
        job, tracking = _require_completed_tracking(view)
        metrics_payload = view["result"]["payload"]
        report_payload = view["report"]["payload"] if view.get("report") else {}

        highlights_raw = HighlightReviewService(repo, artifacts).ensure_timing(job_id, tracking)
        highlights = [_sanitize_highlight(h, job_id) for h in highlights_raw]

        tracks = build_track_explorer(tracking, highlights_raw)
        ball = build_ball_summary(tracking, metrics_payload)
        events = build_evidence_events(tracking, metrics_payload, highlights_raw)
        markers = build_timeline_markers(tracking, metrics_payload, highlights_raw)
        timeline = build_timeline(tracking)

        s_job = _sanitize_job(job)
        src_meta = tracking.get("source_video") if isinstance(tracking.get("source_video"), dict) else {}
        return {
            "job": s_job,
            "metrics": metrics_payload,
            "report": report_payload,
            "overview": {
                "timeline": timeline,
                "warnings": view["result"]["warnings"],
                "limitations": view["result"]["limitations"],
            },
            "tracks": tracks,
            "ball": ball,
            "events": events,
            "timeline_markers": markers,
            "highlights": highlights,
            "media": {
                "original_url": f"/api/jobs/{job_id}/media/original" if s_job["has_source_video"] else None,
                "preview_url": f"/api/jobs/{job_id}/media/preview" if s_job["has_preview"] else None,
                "overlays_url": f"/api/jobs/{job_id}/tracking/overlays",
                "has_source_video": s_job["has_source_video"],
                "has_preview": s_job["has_preview"],
                "fps": float(src_meta.get("fps") or tracking.get("fps") or 30.0),
                "width": int(src_meta.get("width") or tracking.get("width") or 1280),
                "height": int(src_meta.get("height") or tracking.get("height") or 720),
                "total_frames": int(src_meta.get("total_frames") or 0),
                "analyzed_duration_seconds": float(src_meta.get("analyzed_duration_seconds") or metrics_payload.get("duration_seconds") or 0.0),
            },
            "exports": {
                "json": {"available": True, "url": f"/api/jobs/{job_id}/exports/json"},
                "csv": {"available": True, "url": f"/api/jobs/{job_id}/exports/csv"},
                "markdown": {"available": True, "url": f"/api/jobs/{job_id}/exports/markdown"},
                "annotated_video": {
                    "available": s_job["has_preview"],
                    "url": f"/api/jobs/{job_id}/exports/preview" if s_job["has_preview"] else None,
                    "reason": None if s_job["has_preview"] else "Annotated preview video was not generated (analysis-only run).",
                },
                "pdf": {"available": False, "url": None, "reason": "PDF report export is not implemented in the backend."},
                "clip": {"available": False, "url": None, "reason": "Standalone highlight clip export is not implemented in the backend."},
            },
        }

    tactics_cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def _tactics_for(job: dict[str, Any], tracking: dict[str, Any]) -> dict[str, Any]:
        """Tactical analysis for a job, cached until its tracking file changes."""
        path = Path(str(job.get("tracking_output_path") or ""))
        mtime = path.stat().st_mtime if path.is_file() else 0.0
        cached = tactics_cache.get(job["id"])
        if cached is None or cached[0] != mtime:
            if len(tactics_cache) > 8:
                tactics_cache.clear()
            cached = (mtime, compute_tactical_analysis(tracking))
            tactics_cache[job["id"]] = cached
        return cached[1]

    @api.get("/api/jobs/{job_id}/tracking/overlays")
    def get_tracking_overlays(job_id: str) -> dict[str, Any]:
        view = _require_job_view(job_id)
        job, tracking = _require_completed_tracking(view)
        overlays = build_overlay_frames(tracking)
        tactics = _tactics_for(job, tracking)
        track_teams = tactics["track_teams"]
        for frame in overlays["frames"]:
            for player in frame["players"]:
                player["team"] = track_teams.get(str(player["track_id"]))
        overlays["teams"] = tactics["teams"].get("teams", [])
        return overlays

    @api.get("/api/jobs/{job_id}/tactics")
    def get_tactics(job_id: str, max_frames: int = Query(default=900, ge=10, le=5000)) -> dict[str, Any]:
        """Teams, pitch mapping, physical metrics, possession, pitch control, heatmaps and radar frames."""
        view = _require_job_view(job_id)
        job, tracking = _require_completed_tracking(view)
        analysis = _tactics_for(job, tracking)
        positions = analysis["positions"]
        step = max(1, -(-len(positions) // max_frames))
        possession = dict(analysis["possession"])
        possession["timeline"] = possession.get("timeline", [])[::step]
        return {
            **{k: v for k, v in analysis.items() if k not in {"positions", "possession", "track_teams"}},
            "possession": possession,
            "radar_frames": positions[::step],
            "radar_frame_step": step,
        }

    @api.get("/api/jobs/{job_id}/tracking/frames")
    def get_tracking_frames(
        job_id: str,
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=25, ge=1, le=100),
    ) -> dict[str, Any]:
        view = _require_job_view(job_id)
        _, tracking = _require_completed_tracking(view)
        records = tracking.get("records") or []
        return {
            "total_records": len(records),
            "offset": offset,
            "limit": limit,
            "records": records[offset : offset + limit],
        }

    @api.get("/api/jobs/{job_id}/raw")
    def get_raw_data(job_id: str) -> dict[str, Any]:
        view = _require_job_view(job_id)
        job, tracking = _require_completed_tracking(view)
        metrics_payload = dict(view["result"]["payload"])
        report_payload = dict(view["report"]["payload"]) if view.get("report") else {}

        # Redact host filesystem paths from metrics and tracking metadata.
        src = dict(tracking.get("source_video") or {})
        src["path"] = Path(str(src.get("path", job.get("video_filename", "")))).name
        mdl = dict(tracking.get("model") or {})
        mdl["path"] = Path(str(mdl.get("path", DEFAULT_MODEL_PATH))).name
        sanitized_metrics = {
            **metrics_payload,
            "video": Path(str(metrics_payload.get("video", ""))).name,
            "source_video": {
                **dict(metrics_payload.get("source_video") or {}),
                "path": Path(str((metrics_payload.get("source_video") or {}).get("path", ""))).name,
            },
            "processing_config": _sanitize_config(dict(metrics_payload.get("processing_config") or {})),
        }
        return {
            "schema_version": tracking.get("schema_version", "1.0.0"),
            "metrics": sanitized_metrics,
            "agent_results": report_payload,
            "tracking_metadata": {
                "schema_version": tracking.get("schema_version"),
                "run_id": tracking.get("run_id"),
                "pipeline_version": tracking.get("pipeline_version"),
                "generated_at": tracking.get("generated_at"),
                "source_video": src,
                "model": mdl,
                "frames_analyzed": tracking.get("frames_analyzed"),
                "detection_interval": tracking.get("detection_interval"),
                "duration_seconds": tracking.get("duration_seconds"),
                "total_records": len(tracking.get("records") or []),
            },
            "processing_config": _sanitize_config(dict(job.get("config") or {})),
            "job_metadata": _sanitize_job(job),
        }

    @api.patch("/api/jobs/{job_id}/highlights/{highlight_id}")
    def update_highlight(job_id: str, highlight_id: str, body: HighlightUpdateRequest) -> dict[str, Any]:
        view = _require_job_view(job_id)
        job = view["job"]
        existing = repo.get_highlight(highlight_id)
        if existing is None or existing["job_id"] != job_id:
            raise HTTPException(status_code=404, detail={"code": "highlight_not_found", "message": "Candidate highlight not found."})
        if body.review_status is not None and body.review_status not in HIGHLIGHT_REVIEW_STATUSES:
            raise HTTPException(status_code=400, detail={"code": "invalid_status", "message": f"Allowed statuses: {', '.join(HIGHLIGHT_REVIEW_STATUSES)}."})
        updated = HighlightReviewService(repo, artifacts).set_review(
            job,
            highlight_id,
            review_status=body.review_status,
            review_note=body.review_note,
            title=body.title,
        )
        return _sanitize_highlight(updated, job_id)

    @api.get("/api/jobs/{job_id}/heatmap")
    def get_heatmap(
        job_id: str,
        subject: str = Query(default="players"),
        bins_x: int = Query(default=24, ge=4, le=64),
        bins_y: int = Query(default=14, ge=4, le=48),
        track_id: int | None = Query(default=None),
    ) -> dict[str, Any]:
        if subject not in {"players", "ball"}:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_subject", "message": "Heatmap subject must be 'players' or 'ball'."},
            )
        view = _require_job_view(job_id)
        _, tracking = _require_completed_tracking(view)
        width, height, _ = get_video_dimensions(tracking)
        if width <= 0:
            width = 1280
        if height <= 0:
            height = 720
        ranked = rank_tracks_by_movement(tracking)
        positions = build_positions(tracking, kind=subject)
        if subject == "players" and track_id is not None:
            positions = [p for p in positions if p["track_id"] == track_id]
        cells = build_heatmap(positions, width=width, height=height, bins_x=bins_x, bins_y=bins_y)
        max_count = max((c["count"] for c in cells), default=0)

        # Keep point payloads lightweight on long videos while preserving spatial distribution.
        if len(positions) > 4000:
            step = max(1, len(positions) // 4000)
            sampled_points = positions[::step][:4000]
        else:
            sampled_points = positions
        points = [
            {
                "x": p["x"],
                "y": p["y"],
                "track_id": p["track_id"],
                "timestamp_seconds": p["timestamp_seconds"],
            }
            for p in sampled_points
        ]

        return {
            "width": width,
            "height": height,
            "subject": subject,
            "track_id": track_id if subject == "players" else None,
            "bins_x": bins_x,
            "bins_y": bins_y,
            "total_positions": len(positions),
            "max_count": max_count,
            "cells": cells,
            "points": points,
            "available_tracks": ranked[:30],
            "limitation": (
                "Camera pans shift the frame, so heatmap density reflects image-pixel screen position "
                "rather than fixed pitch zones or metres."
            ),
        }

    @api.post("/api/jobs/{job_id}/chat")
    def chat_about_match(job_id: str, body: MatchChatRequest) -> dict[str, Any]:
        view = _require_job_view(job_id)
        job, tracking = _require_completed_tracking(view)
        metrics_payload = view["result"]["payload"]
        highlights_raw = HighlightReviewService(repo, artifacts).ensure_timing(job_id, tracking)
        ball = build_ball_summary(tracking, metrics_payload)
        events = build_evidence_events(tracking, metrics_payload, highlights_raw)
        settings = repo.get_settings()
        cfg = dict(job.get("config") or {})
        selected_model = (
            body.model.strip()
            if body.model and body.model.strip()
            else str(cfg.get("ollama_model") or settings.get("ollama_model") or DEFAULT_OLLAMA_MODEL)
        )
        base_url = str(settings.get("ollama_url") or DEFAULT_OLLAMA_BASE_URL)
        return answer_match_question(
            question=body.question,
            metrics=metrics_payload,
            highlights=highlights_raw,
            events=events,
            ball_summary=ball,
            history=[{"role": m.role, "content": m.content} for m in body.history],
            ollama_model=selected_model,
            ollama_base_url=base_url,
        )

    @api.get("/api/jobs/{job_id}/media/{kind}")
    def stream_media(job_id: str, kind: str) -> FileResponse:
        view = _require_job_view(job_id)
        job = view["job"]
        if kind == "original":
            path = Path(str(job.get("input_video_path") or ""))
        elif kind == "preview":
            path = Path(str(job.get("preview_output_path") or ""))
        else:
            raise HTTPException(status_code=404, detail={"code": "unknown_media", "message": "Media kind must be original or preview."})
        if not path.is_file():
            raise HTTPException(status_code=404, detail={"code": "media_missing", "message": f"{kind.title()} video artifact is not available."})
        return FileResponse(path, media_type="video/mp4", filename=path.name)

    @api.get("/api/jobs/{job_id}/exports/{fmt}")
    def export_artifact(job_id: str, fmt: str) -> Response:
        if fmt in {"pdf", "clip"}:
            raise HTTPException(
                status_code=501,
                detail={"code": "export_not_implemented", "message": f"{fmt.upper()} export is not implemented in the backend."},
            )
        view = _require_job_view(job_id)
        job, tracking = _require_completed_tracking(view)
        metrics_payload = view["result"]["payload"]
        report_payload = view["report"]["payload"] if view.get("report") else {}

        if fmt == "json":
            bundle = get_raw_data(job_id)
            return JSONResponse(
                content=bundle,
                headers={"Content-Disposition": f'attachment; filename="{job_id}_bundle.json"'},
            )
        if fmt == "metrics-json":
            return JSONResponse(
                content=get_raw_data(job_id)["metrics"],
                headers={"Content-Disposition": f'attachment; filename="{job_id}_metrics.json"'},
            )
        if fmt == "agent-json":
            return JSONResponse(
                content=report_payload,
                headers={"Content-Disposition": f'attachment; filename="{job_id}_agent_results.json"'},
            )
        if fmt == "tracking-json":
            sanitized_tracking = {**tracking, "video": Path(str(tracking.get("video", ""))).name}
            return JSONResponse(
                content=sanitized_tracking,
                headers={"Content-Disposition": f'attachment; filename="{job_id}_tracking.json"'},
            )
        if fmt == "csv":
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(["track_id", "visible_samples", "visible_seconds_estimate", "movement_pixels", "average_confidence", "first_seen_seconds", "last_seen_seconds", "quality"])
            for row in build_track_explorer(tracking, view["highlights"]):
                writer.writerow([
                    row["track_id"], row["visible_samples"], row["visible_seconds_estimate"],
                    row["movement_pixels"], row["average_confidence"], row["first_seen_seconds"],
                    row["last_seen_seconds"], row["quality"],
                ])
            return Response(
                content=buf.getvalue(),
                media_type="text/csv; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{job_id}_tracks.csv"'},
            )
        if fmt == "markdown":
            job_paths = artifacts.get_job_paths(job["project_id"], job["match_id"], job["id"])
            md_path = artifacts.export_markdown_report(job_paths, job, metrics_payload, report_payload)
            return Response(
                content=md_path.read_text(encoding="utf-8"),
                media_type="text/markdown; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{job_id}_report.md"'},
            )
        if fmt == "preview":
            preview_path = Path(str(job.get("preview_output_path") or ""))
            if not preview_path.is_file():
                raise HTTPException(status_code=404, detail={"code": "preview_missing", "message": "Annotated preview video was not generated for this run."})
            return FileResponse(preview_path, media_type="video/mp4", filename=f"{job_id}_preview.mp4")

        raise HTTPException(status_code=404, detail={"code": "unknown_export", "message": f"Unsupported export format '{fmt}'."})

    icon_path = root / "pitchline" / "assets" / "pitchline.ico"
    if icon_path.is_file():
        @api.get("/favicon.ico", include_in_schema=False)
        def favicon() -> FileResponse:
            return FileResponse(icon_path, media_type="image/x-icon")

    dist_dir = Path(frontend_dist_dir) if frontend_dist_dir else (root / "frontend" / "dist")
    index_html = dist_dir / "index.html"
    if index_html.is_file():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            api.mount("/assets", StaticFiles(directory=assets_dir), name="frontend-assets")

        resolved_dist = dist_dir.resolve()

        @api.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str) -> FileResponse:
            if full_path == "api" or full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail={"code": "not_found", "message": "API endpoint not found."})
            if full_path:
                candidate = (dist_dir / full_path).resolve()
                if candidate.is_relative_to(resolved_dist) and candidate.is_file():
                    return FileResponse(candidate)
            return FileResponse(
                index_html,
                headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
            )

    return api


app = create_app()
