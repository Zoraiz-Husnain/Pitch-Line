"""Background worker process entrypoint for PitchLine jobs."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any

from pitchline.config import ProcessingConfig
from pitchline.db import DEFAULT_DB_PATH
from pitchline.exceptions import PitchLineError, ProcessingCancelledError
from pitchline.logging_utils import configure_logging, get_logger, log_event
from pitchline.pipeline import PitchLineService
from pitchline.progress import ProgressEvent
from pitchline.repository import PitchLineRepository
from pitchline.review import attach_highlight_windows

logger = get_logger("worker")

_STAGE_DESCRIPTIONS: dict[str, str] = {
    "validating": "Validating input video, model weights, and output paths.",
    "loading_model": "Loading YOLO detection model.",
    "detecting": "Running sampled person and ball detection.",
    "tracking": "Updating independent player and ball trackers.",
    "writing_preview": "Rendering annotated preview video.",
    "calculating_metrics": "Calculating structured tracking metrics.",
    "generating_report": "Generating deterministic and optional LLM reports.",
    "complete": "Analysis finished and persisted.",
}


def _config_from_job(job: dict[str, Any]) -> ProcessingConfig:
    cfg = dict(job.get("config") or {})
    return ProcessingConfig(
        source_video=cfg.get("source_video", job["input_video_path"]),
        model_path=cfg.get("model_path", "yolo11s.pt"),
        confidence=float(cfg.get("confidence", 0.3)),
        ball_confidence=float(cfg.get("ball_confidence", 0.08)),
        iou_threshold=float(cfg.get("iou_threshold", 0.5)),
        detect_every=int(cfg.get("detect_every", 5)),
        image_size=int(cfg.get("image_size", 640)),
        max_seconds=float(cfg["max_seconds"]) if cfg.get("max_seconds") is not None else None,
        analysis_only=bool(cfg.get("analysis_only", True)),
        preview_output_path=cfg.get("preview_output_path", job.get("preview_output_path")),
        tracking_output_path=cfg.get("tracking_output_path", job["tracking_output_path"]),
        metrics_output_path=cfg.get("metrics_output_path", job["metrics_output_path"]),
        agent_output_path=cfg.get("agent_output_path", job["agent_output_path"]),
        preview_max_seconds=(
            float(cfg["preview_max_seconds"]) if cfg.get("preview_max_seconds") is not None else None
        ),
        device=str(cfg.get("device", "auto")),
        use_ollama=bool(cfg.get("use_ollama", False)),
        ollama_model=str(cfg.get("ollama_model", "qwen2.5:0.5b")),
        ollama_base_url=str(cfg.get("ollama_base_url", "http://localhost:11434")),
        ollama_timeout=float(cfg.get("ollama_timeout", 120.0)),
    )


def execute_job(
    db_path: str | Path,
    job_id: str,
    *,
    service: PitchLineService | None = None,
) -> dict[str, Any]:
    """Execute a queued PitchLine job and persist status, progress, events, and results."""
    repo = PitchLineRepository(db_path)
    job = repo.get_job(job_id)
    if job is None:
        raise PitchLineError(f"Job '{job_id}' was not found in database '{db_path}'.")

    job_dir = Path(job["job_dir"])
    cancel_flag_path = job_dir / ".cancel"
    start_time = time.monotonic()

    if cancel_flag_path.exists() or repo.is_cancel_requested(job_id):
        repo.mark_job_cancelled(job_id, stage="queued", elapsed_seconds=0.0)
        repo.add_job_event(job_id, "cancelled", "Job cancelled before worker execution started.", level="warning")
        return repo.get_job(job_id) or job

    config = _config_from_job(job)
    repo.mark_job_running(job_id, os.getpid())
    repo.add_job_event(job_id, "validating", "Background worker started processing.")

    last_stage: str | None = None
    last_write_time = 0.0
    logged_stages: set[str] = {"queued", "validating"}

    def cancel_check() -> bool:
        return cancel_flag_path.exists() or repo.is_cancel_requested(job_id)

    def progress_callback(event: ProgressEvent) -> None:
        nonlocal last_stage, last_write_time
        now = time.monotonic()
        stage_changed = event.stage != last_stage
        is_terminal_pct = event.percentage >= 100.0
        if stage_changed or is_terminal_pct or (now - last_write_time) >= 0.25:
            repo.update_job_progress(
                job_id,
                stage=event.stage,
                progress=event.percentage,
                frames_processed=event.frames_processed,
                total_frames=event.total_frames,
                elapsed_seconds=event.elapsed_seconds,
                eta_seconds=event.eta_seconds,
            )
            last_write_time = now
            last_stage = event.stage

        if event.stage not in logged_stages:
            logged_stages.add(event.stage)
            msg = _STAGE_DESCRIPTIONS.get(event.stage, event.message or f"Entered stage {event.stage}.")
            repo.add_job_event(job_id, event.stage, msg)

    pipeline = service or PitchLineService()
    try:
        result = pipeline.run(
            config,
            progress_callback=progress_callback,
            cancel_check=cancel_check,
            show_progress_bar=False,
            run_id=job_id,
        )

        if cancel_check():
            raise ProcessingCancelledError(
                "Processing was cancelled before finalizing results.",
                stage="complete",
            )

        repo.save_analysis_result(job_id, result.metrics)
        repo.save_report(job_id, result.agent_results)
        repo.save_candidate_highlights(
            job_id,
            attach_highlight_windows(
                result.tracking_data,
                result.agent_results.get("candidate_highlights", []),
            ),
        )

        if result.tracking_output_path.exists():
            repo.register_artifact(job_id, "tracking", result.tracking_output_path)
        if result.metrics_output_path and result.metrics_output_path.exists():
            repo.register_artifact(job_id, "metrics", result.metrics_output_path)
        if result.agent_output_path and result.agent_output_path.exists():
            repo.register_artifact(job_id, "agent_results", result.agent_output_path)
        if result.preview_output_path and result.preview_output_path.exists():
            repo.register_artifact(job_id, "preview", result.preview_output_path)

        repo.mark_job_completed(
            job_id,
            elapsed_seconds=result.elapsed_seconds,
            preview_output_path=result.preview_output_path,
        )
        repo.add_job_event(
            job_id,
            "complete",
            f"Analysis completed in {result.elapsed_seconds:.2f}s.",
        )
        log_event(
            logger,
            logging.INFO,
            "Background worker completed job",
            run_id=job_id,
            stage="complete",
            elapsed_seconds=result.elapsed_seconds,
        )
    except ProcessingCancelledError as exc:
        elapsed = time.monotonic() - start_time
        repo.mark_job_cancelled(
            job_id,
            stage=exc.stage or last_stage,
            elapsed_seconds=elapsed,
            reason=exc.to_user_message(),
        )
        repo.add_job_event(
            job_id,
            exc.stage or (last_stage or "cancelled"),
            exc.to_user_message(),
            level="warning",
        )
        log_event(
            logger,
            logging.WARNING,
            "Background worker cancelled job",
            run_id=job_id,
            stage=exc.stage or last_stage,
            elapsed_seconds=elapsed,
        )
    except PitchLineError as exc:
        elapsed = time.monotonic() - start_time
        repo.mark_job_failed(
            job_id,
            error_type=type(exc).__name__,
            error_message=exc.to_user_message(),
            stage=exc.stage or last_stage,
            elapsed_seconds=elapsed,
        )
        repo.add_job_event(
            job_id,
            exc.stage or (last_stage or "failed"),
            exc.to_user_message(),
            level="error",
        )
        log_event(
            logger,
            logging.ERROR,
            f"Background worker failed job: {exc.message}",
            run_id=job_id,
            stage=exc.stage or last_stage,
            elapsed_seconds=elapsed,
            error_type=type(exc).__name__,
        )
    except Exception as exc:
        elapsed = time.monotonic() - start_time
        message = f"Unexpected worker error ({type(exc).__name__}): {exc}"
        repo.mark_job_failed(
            job_id,
            error_type=type(exc).__name__,
            error_message=message,
            stage=last_stage,
            elapsed_seconds=elapsed,
        )
        repo.add_job_event(job_id, last_stage or "failed", message, level="error")
        log_event(
            logger,
            logging.ERROR,
            message,
            run_id=job_id,
            stage=last_stage,
            elapsed_seconds=elapsed,
            error_type=type(exc).__name__,
        )

    return repo.get_job(job_id) or job


def main(argv: list[str] | None = None) -> int:
    configure_logging()
    parser = argparse.ArgumentParser(description="PitchLine background job worker")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="Path to SQLite database")
    parser.add_argument("--job-id", required=True, help="Job ID to execute")
    args = parser.parse_args(argv)

    try:
        execute_job(args.db, args.job_id)
        return 0
    except PitchLineError as exc:
        print(f"[PitchLine Worker Error] {exc.to_user_message()}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
