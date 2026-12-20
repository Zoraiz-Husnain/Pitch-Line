"""Background job manager, processing profiles, and diagnostics for PitchLine."""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

import requests

from pitchline.artifacts import ArtifactService
from pitchline.config import (
    DEFAULT_BALL_CONFIDENCE,
    DEFAULT_CONFIDENCE,
    DEFAULT_DEVICE,
    DEFAULT_IOU_THRESHOLD,
    DEFAULT_MODEL_PATH,
    DEFAULT_OLLAMA_BASE_URL,
    DEFAULT_OLLAMA_MODEL,
    ProcessingConfig,
)
from pitchline.exceptions import StorageError, VideoDecodeError
from pitchline.logging_utils import get_logger, log_event
from pitchline.repository import DEFAULT_PROJECT_ID, PitchLineRepository
from pitchline.schemas import generate_run_id
from pitchline.video import read_video_info

logger = get_logger("jobs")

VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv"}

PROCESSING_PROFILES: dict[str, dict[str, Any]] = {
    "quick": {
        "label": "Quick",
        "description": "Fast overview pass (detect every 5 frames, 640px inference).",
        "detect_every": 5,
        "image_size": 640,
        "confidence": 0.30,
        "ball_confidence": 0.08,
        "iou_threshold": 0.50,
    },
    "balanced": {
        "label": "Balanced",
        "description": "Recommended default (every 5 frames, 960px for better ball recall).",
        "detect_every": 5,
        "image_size": 960,
        "confidence": 0.30,
        "ball_confidence": 0.08,
        "iou_threshold": 0.50,
    },
    "detailed": {
        "label": "Detailed",
        "description": "Densest tracking (every 2 frames, 960px inference).",
        "detect_every": 2,
        "image_size": 960,
        "confidence": 0.25,
        "ball_confidence": 0.08,
        "iou_threshold": 0.50,
    },
    "custom": {
        "label": "Custom",
        "description": "Specify exact detection interval, image size, confidence, and IoU.",
        "detect_every": 5,
        "image_size": 640,
        "confidence": 0.30,
        "ball_confidence": 0.08,
        "iou_threshold": 0.50,
    },
}


def is_process_alive(pid: int | None) -> bool:
    """Return True if a local OS process with the given PID is still running."""
    if pid is None or pid <= 0:
        return False

    if os.name == "nt":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)

    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def probe_video_metadata(video_path: str | Path) -> dict[str, Any]:
    """Read lightweight video stream metadata without running YOLO."""
    path = Path(video_path)
    if not path.exists() or not path.is_file():
        return {"readable": False, "error": f"Video file not found: {path}"}
    try:
        info = read_video_info(path)
        fps = float(info.fps)
        total_frames = int(info.total_frames)
        return {
            "readable": True,
            "path": str(path),
            "filename": path.name,
            "size_bytes": path.stat().st_size,
            "fps": fps,
            "width": int(info.width),
            "height": int(info.height),
            "total_frames": total_frames,
            "duration_seconds": round(total_frames / fps, 2) if fps > 0 else 0.0,
        }
    except VideoDecodeError as exc:
        return {"readable": False, "path": str(path), "filename": path.name, "error": exc.to_user_message()}


def list_local_videos(root_dir: str | Path) -> list[Path]:
    """Find local video files in the project root directory."""
    root = Path(root_dir)
    if not root.exists():
        return []
    videos = [
        p
        for p in sorted(root.iterdir(), key=lambda item: (item.name != "match_video.mp4", item.name.lower()))
        if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS
    ]
    return videos


def check_model_readiness(model_path: str | Path) -> dict[str, Any]:
    """Verify whether the configured YOLO weights file exists on disk."""
    path = Path(model_path)
    if path.exists() and path.is_file():
        size_mb = round(path.stat().st_size / (1024 * 1024), 2)
        return {"ready": True, "path": str(path), "size_mb": size_mb, "message": f"Ready ({size_mb} MB)"}
    return {"ready": False, "path": str(path), "size_mb": 0.0, "message": f"Missing weights file: {path}"}


def check_ollama_availability(base_url: str = DEFAULT_OLLAMA_BASE_URL, timeout: float = 1.5) -> dict[str, Any]:
    """Check whether the local Ollama HTTP server responds on /api/tags."""
    url = f"{base_url.rstrip('/')}/api/tags"
    try:
        resp = requests.get(url, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        models = [item.get("name") for item in data.get("models", []) if item.get("name")]
        return {
            "available": True,
            "base_url": base_url,
            "models": models,
            "message": f"Connected ({len(models)} model(s) installed)" if models else "Connected",
        }
    except (requests.RequestException, ValueError) as exc:
        return {
            "available": False,
            "base_url": base_url,
            "models": [],
            "message": f"Unavailable ({type(exc).__name__})",
        }


def estimate_processing_info(
    metadata: dict[str, Any],
    *,
    detect_every: int,
    image_size: int,
    max_seconds: float | None,
    render_preview: bool,
) -> dict[str, Any]:
    """Estimate frame workload and approximate laptop CPU processing time."""
    if not metadata.get("readable"):
        return {
            "frames_to_scan": 0,
            "sampled_detections": 0,
            "estimated_seconds": None,
            "summary": "Select a readable video to estimate processing workload.",
        }

    fps = float(metadata.get("fps") or 30.0)
    total_frames = int(metadata.get("total_frames") or 0)
    frames_to_scan = (
        total_frames
        if max_seconds is None
        else min(total_frames, max(1, int(float(max_seconds) * fps)))
    )
    sampled_detections = (frames_to_scan + max(1, detect_every) - 1) // max(1, detect_every)

    # Approximate CPU heuristic (~0.08s per 640px inference, faster at 480px, plus overhead)
    sec_per_det = 0.17 if image_size >= 960 else (0.08 if image_size >= 640 else 0.055)
    preview_overhead = frames_to_scan * 0.012 if render_preview else 0.0
    estimated_seconds = round(2.5 + sampled_detections * sec_per_det + preview_overhead, 1)

    return {
        "frames_to_scan": frames_to_scan,
        "sampled_detections": sampled_detections,
        "estimated_seconds": estimated_seconds,
        "summary": f"~{sampled_detections} YOLO passes across {frames_to_scan} frames",
    }


WorkerLauncher = Callable[[dict[str, Any], Path, Path], int]


class JobManager:
    """Coordinates local background PitchLine jobs backed by SQLite and ArtifactService."""

    def __init__(
        self,
        repository: PitchLineRepository | None = None,
        artifacts: ArtifactService | None = None,
        *,
        project_root: str | Path | None = None,
        worker_launcher: WorkerLauncher | None = None,
    ) -> None:
        self.repo = repository or PitchLineRepository()
        self.artifacts = artifacts or ArtifactService()
        self.project_root = Path(project_root) if project_root else Path(__file__).resolve().parent.parent
        self._worker_launcher = worker_launcher or self._launch_subprocess_worker

    def _launch_subprocess_worker(self, job: dict[str, Any], db_path: Path, log_path: Path) -> int:
        exe = Path(sys.executable)
        if exe.name.lower() == "pythonw.exe":
            console_python = exe.with_name("python.exe")
            if console_python.is_file():
                exe = console_python
        cmd = [
            str(exe),
            "-m",
            "pitchline.worker",
            "--db",
            str(db_path.resolve()),
            "--job-id",
            str(job["id"]),
        ]
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as log_handle:
            proc = subprocess.Popen(
                cmd,
                cwd=str(self.project_root),
                stdout=log_handle,
                stderr=log_handle,
                creationflags=creationflags,
                close_fds=(os.name != "nt"),
            )
        return int(proc.pid)

    def create_job(
        self,
        *,
        source_video: str | Path,
        project_id: str = DEFAULT_PROJECT_ID,
        project_name: str = "Local Matches",
        match_id: str | None = None,
        match_title: str | None = None,
        source_type: str = "local",
        profile_name: str = "balanced",
        model_path: str | Path = DEFAULT_MODEL_PATH,
        confidence: float = DEFAULT_CONFIDENCE,
        ball_confidence: float = DEFAULT_BALL_CONFIDENCE,
        iou_threshold: float = DEFAULT_IOU_THRESHOLD,
        detect_every: int = 5,
        image_size: int = 640,
        max_seconds: float | None = None,
        analysis_only: bool = True,
        preview_max_seconds: float | None = None,
        device: str = DEFAULT_DEVICE,
        use_ollama: bool = False,
        ollama_model: str = DEFAULT_OLLAMA_MODEL,
        ollama_base_url: str = DEFAULT_OLLAMA_BASE_URL,
    ) -> dict[str, Any]:
        """Create project/match/video/config records, prepare job folder, and queue job."""
        project = self.repo.create_project(project_name, project_id=project_id)
        video_path = Path(source_video)
        resolved_title = (match_title or "").strip() or video_path.stem or "Match analysis"
        match = self.repo.create_match(project["id"], resolved_title, match_id=match_id)

        meta = probe_video_metadata(video_path)
        size_bytes = video_path.stat().st_size if video_path.exists() and video_path.is_file() else 0
        video_record = self.repo.create_video(
            match["id"],
            video_path,
            source_type=source_type,
            size_bytes=size_bytes,
            fps=meta.get("fps"),
            width=meta.get("width"),
            height=meta.get("height"),
            total_frames=meta.get("total_frames"),
            duration_seconds=meta.get("duration_seconds"),
        )

        job_id = f"job-{generate_run_id()}"
        job_paths = self.artifacts.prepare_job_directories(project["id"], match["id"], job_id)

        config = ProcessingConfig(
            source_video=str(video_path),
            model_path=str(model_path),
            confidence=float(confidence),
            ball_confidence=float(ball_confidence),
            iou_threshold=float(iou_threshold),
            detect_every=int(detect_every),
            image_size=int(image_size),
            max_seconds=float(max_seconds) if max_seconds is not None else None,
            analysis_only=bool(analysis_only),
            preview_output_path=str(job_paths.preview_path),
            tracking_output_path=str(job_paths.tracking_path),
            metrics_output_path=str(job_paths.metrics_path),
            agent_output_path=str(job_paths.agent_results_path),
            preview_max_seconds=(
                float(preview_max_seconds) if (not analysis_only and preview_max_seconds is not None) else None
            ),
            device=str(device),
            use_ollama=bool(use_ollama),
            ollama_model=str(ollama_model),
            ollama_base_url=str(ollama_base_url),
        )
        config_record = self.repo.create_configuration(profile_name, config.to_dict())

        total_frames = int(meta.get("total_frames") or 0)
        if total_frames > 0 and max_seconds is not None and meta.get("fps"):
            total_frames = min(total_frames, max(1, int(float(max_seconds) * float(meta["fps"]))))

        job = self.repo.create_job(
            job_id=job_id,
            project_id=project["id"],
            match_id=match["id"],
            video_id=video_record["id"],
            config_id=config_record["id"],
            input_video_path=str(video_path),
            job_dir=job_paths.job_dir,
            tracking_output_path=job_paths.tracking_path,
            metrics_output_path=job_paths.metrics_path,
            agent_output_path=job_paths.agent_results_path,
            preview_output_path=None if analysis_only else job_paths.preview_path,
            total_frames=total_frames,
        )
        log_event(
            logger,
            logging.INFO,
            "Created analysis job",
            run_id=job_id,
            stage="queued",
            input_path=video_path,
            model_path=model_path,
        )
        return self.repo.get_job(job["id"]) or job

    def queue_job(self, job_id: str) -> dict[str, Any]:
        """Verify and return a queued job record."""
        job = self.repo.get_job(job_id)
        if job is None:
            raise StorageError(f"Job '{job_id}' does not exist.")
        return job

    def start_job(self, job_id: str) -> dict[str, Any]:
        """Spawn the background worker process for a queued job."""
        job = self.queue_job(job_id)
        if job["status"] != "queued":
            raise StorageError(f"Job '{job_id}' cannot be started because its status is '{job['status']}'.")
        log_path = Path(job["job_dir"]) / "worker.log"
        pid = self._worker_launcher(job, self.repo.db_path, log_path)
        self.repo.set_worker_pid(job_id, pid)
        self.repo.add_job_event(job_id, "queued", f"Dispatched background worker process (PID {pid}).")
        return self.repo.get_job(job_id) or job

    def submit_job(self, **kwargs: Any) -> dict[str, Any]:
        """Create a job and immediately start its background worker."""
        job = self.create_job(**kwargs)
        return self.start_job(job["id"])

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        """Request cooperative cancellation of a queued or running job."""
        job = self.repo.get_job(job_id)
        if job is None:
            raise StorageError(f"Job '{job_id}' was not found.")
        if job["status"] not in {"queued", "running"}:
            return job

        cancel_flag = Path(job["job_dir"]) / ".cancel"
        try:
            cancel_flag.parent.mkdir(parents=True, exist_ok=True)
            cancel_flag.write_text("cancel\n", encoding="utf-8")
        except OSError:
            pass

        self.repo.request_job_cancel(job_id)
        self.repo.add_job_event(job_id, job["current_stage"], "Cancellation requested by user.", level="warning")

        # If queued (not yet active) or worker PID is already gone, finalize cancellation immediately.
        pid = job.get("worker_pid")
        if job["status"] == "queued" and (pid is None or not is_process_alive(pid)):
            self.repo.mark_job_cancelled(
                job_id,
                stage="queued",
                elapsed_seconds=0.0,
                reason="Job cancelled while queued.",
            )
        elif job["status"] == "running" and not is_process_alive(pid):
            self.repo.mark_job_cancelled(
                job_id,
                stage=job["current_stage"],
                elapsed_seconds=job.get("elapsed_seconds"),
                reason="Worker process stopped after cancellation request.",
            )

        return self.repo.get_job(job_id) or job

    def get_job_status(self, job_id: str) -> dict[str, Any] | None:
        return self.repo.get_job(job_id)

    def get_job_view(self, job_id: str) -> dict[str, Any] | None:
        return self.repo.get_job_view(job_id)

    def list_jobs(
        self,
        *,
        limit: int = 50,
        status: str | None = None,
        project_id: str | None = None,
    ) -> list[dict[str, Any]]:
        return self.repo.list_jobs(limit=limit, status=status, project_id=project_id)

    def recover_interrupted_jobs(self) -> list[str]:
        """Mark active jobs whose worker process is no longer alive as interrupted."""
        recovered: list[str] = []
        for status in ("running", "queued"):
            for job in self.repo.list_jobs(limit=200, status=status):
                pid = job.get("worker_pid")
                if status == "running" and pid is None:
                    self.repo.mark_job_interrupted(
                        job["id"],
                        reason="Running job had no active worker process recorded and was marked interrupted.",
                    )
                    self.repo.add_job_event(
                        job["id"],
                        job["current_stage"],
                        "Recovered interrupted running job with missing worker PID on startup.",
                        level="warning",
                    )
                    recovered.append(job["id"])
                elif pid is not None and not is_process_alive(pid):
                    if job.get("cancel_requested"):
                        self.repo.mark_job_cancelled(
                            job["id"],
                            stage=job["current_stage"],
                            elapsed_seconds=job.get("elapsed_seconds"),
                            reason="Job cancelled before worker finished.",
                        )
                    else:
                        self.repo.mark_job_interrupted(
                            job["id"],
                            reason=(
                                f"Background worker (PID {pid}) stopped unexpectedly during stage "
                                f"'{job['current_stage']}'. Re-run the analysis to produce complete results."
                            ),
                        )
                        self.repo.add_job_event(
                            job["id"],
                            job["current_stage"],
                            f"Worker PID {pid} is no longer running; marked job as interrupted.",
                            level="warning",
                        )
                    recovered.append(job["id"])
        return recovered
