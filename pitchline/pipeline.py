"""Reusable end-to-end processing pipeline service for PitchLine."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from pitchline.agents_engine import run_agents_from_metrics
from pitchline.config import ProcessingConfig
from pitchline.exceptions import PitchLineError, ProcessingCancelledError
from pitchline.logging_utils import get_logger, log_event
from pitchline.metrics_engine import calculate_metrics
from pitchline.progress import (
    CancelCheck,
    PipelineStage,
    ProgressCallback,
    ProgressTracker,
)
from pitchline.schemas import PIPELINE_VERSION, generate_run_id, write_json_atomic
from pitchline.video import process_video_with_config

logger = get_logger("pipeline")

VideoProcessorFn = Callable[..., dict[str, Any]]
MetricsCalculatorFn = Callable[[dict[str, Any]], dict[str, Any]]
AgentRunnerFn = Callable[..., dict[str, Any]]


@dataclass
class PipelineResult:
    """Structured outcome returned by PitchLineService.run."""

    run_id: str
    pipeline_version: str
    config: ProcessingConfig
    tracking_data: dict[str, Any]
    metrics: dict[str, Any]
    agent_results: dict[str, Any]
    tracking_output_path: Path
    metrics_output_path: Path | None
    agent_output_path: Path | None
    preview_output_path: Path | None
    elapsed_seconds: float
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize pipeline result summary and artifacts to a dictionary."""
        return {
            "run_id": self.run_id,
            "pipeline_version": self.pipeline_version,
            "elapsed_seconds": round(self.elapsed_seconds, 3),
            "warnings": list(self.warnings),
            "outputs": {
                "tracking_output_path": str(self.tracking_output_path),
                "metrics_output_path": str(self.metrics_output_path) if self.metrics_output_path else None,
                "agent_output_path": str(self.agent_output_path) if self.agent_output_path else None,
                "preview_output_path": str(self.preview_output_path) if self.preview_output_path else None,
            },
            "metrics": self.metrics,
            "agent_results": self.agent_results,
        }


def _check_cancelled(cancel_check: CancelCheck | None, stage: PipelineStage) -> None:
    if cancel_check is not None and cancel_check():
        raise ProcessingCancelledError(
            "Pipeline execution was cancelled.",
            stage=stage.value,
            hint="Re-run analysis when ready.",
        )


class PitchLineService:
    """Orchestrates validation, video tracking, metrics, and report generation."""

    def __init__(
        self,
        *,
        video_processor: VideoProcessorFn | None = None,
        metrics_calculator: MetricsCalculatorFn | None = None,
        agent_runner: AgentRunnerFn | None = None,
    ) -> None:
        self._video_processor = video_processor or process_video_with_config
        self._metrics_calculator = metrics_calculator or calculate_metrics
        self._agent_runner = agent_runner or run_agents_from_metrics

    def run(
        self,
        config: ProcessingConfig,
        *,
        progress_callback: ProgressCallback | None = None,
        cancel_check: CancelCheck | None = None,
        show_progress_bar: bool = False,
        run_id: str | None = None,
    ) -> PipelineResult:
        """Execute the full PitchLine pipeline and return a structured result."""
        active_run_id = run_id or generate_run_id()
        tracker = ProgressTracker(callback=progress_callback, run_id=active_run_id)
        start_time = time.monotonic()
        current_stage = PipelineStage.VALIDATING

        log_event(
            logger,
            logging.INFO,
            "Starting PitchLine pipeline run",
            run_id=active_run_id,
            stage=current_stage.value,
            input_path=config.source_video,
            model_path=config.model_path,
            analysis_only=config.analysis_only,
            detect_every=config.detect_every,
            image_size=config.image_size,
        )

        try:
            tracker.emit(
                PipelineStage.VALIDATING,
                0.0,
                message="Validating input video, model, and output paths",
            )
            config.validate()
            _check_cancelled(cancel_check, PipelineStage.VALIDATING)

            current_stage = PipelineStage.DETECTING
            tracking_data = self._video_processor(
                config,
                run_id=active_run_id,
                progress_tracker=tracker,
                cancel_check=cancel_check,
                show_progress_bar=show_progress_bar,
            )

            _check_cancelled(cancel_check, PipelineStage.CALCULATING_METRICS)
            current_stage = PipelineStage.CALCULATING_METRICS
            total_frames = int(
                tracking_data.get("source_video", {}).get(
                    "analyzed_frames_limit",
                    tracking_data.get("frames_analyzed", 0),
                )
            )
            tracker.emit(
                PipelineStage.CALCULATING_METRICS,
                85.0,
                frames_processed=total_frames,
                total_frames=total_frames,
                eta_seconds=0.0,
                message="Calculating structured match metrics",
            )
            metrics = self._metrics_calculator(tracking_data)
            _check_cancelled(cancel_check, PipelineStage.CALCULATING_METRICS)
            metrics_output_path = (
                Path(config.metrics_output_path) if config.metrics_output_path is not None else None
            )
            if metrics_output_path is not None:
                write_json_atomic(metrics_output_path, metrics)

            _check_cancelled(cancel_check, PipelineStage.GENERATING_REPORT)
            current_stage = PipelineStage.GENERATING_REPORT
            tracker.emit(
                PipelineStage.GENERATING_REPORT,
                92.0,
                frames_processed=total_frames,
                total_frames=total_frames,
                eta_seconds=0.0,
                message="Running deterministic analysis agents and report generation",
            )
            agent_output_path = (
                Path(config.agent_output_path) if config.agent_output_path is not None else None
            )
            agent_results = self._agent_runner(
                metrics,
                output_path=None,
                use_ollama=config.use_ollama,
                ollama_model=config.ollama_model,
                ollama_base_url=config.ollama_base_url,
                ollama_timeout=config.ollama_timeout,
                run_id=active_run_id,
            )
            _check_cancelled(cancel_check, PipelineStage.GENERATING_REPORT)
            if agent_output_path is not None:
                write_json_atomic(agent_output_path, agent_results)

            elapsed = time.monotonic() - start_time
            warnings = list(metrics.get("warnings", []))
            if agent_results.get("fallback", {}).get("used"):
                warnings.append(
                    f"Ollama fallback used: {agent_results.get('ollama_error', 'service unavailable')}"
                )

            current_stage = PipelineStage.COMPLETE
            tracker.emit(
                PipelineStage.COMPLETE,
                100.0,
                frames_processed=total_frames,
                total_frames=total_frames,
                eta_seconds=0.0,
                message="PitchLine analysis complete",
            )

            log_event(
                logger,
                logging.INFO,
                "Completed PitchLine pipeline run",
                run_id=active_run_id,
                stage=PipelineStage.COMPLETE.value,
                input_path=config.source_video,
                model_path=config.model_path,
                elapsed_seconds=elapsed,
                provider=agent_results.get("provider"),
                warning_count=len(warnings),
            )

            preview_output_path = (
                Path(config.preview_output_path)
                if not config.analysis_only and config.preview_output_path is not None
                else None
            )

            return PipelineResult(
                run_id=active_run_id,
                pipeline_version=PIPELINE_VERSION,
                config=config,
                tracking_data=tracking_data,
                metrics=metrics,
                agent_results=agent_results,
                tracking_output_path=Path(config.tracking_output_path),
                metrics_output_path=metrics_output_path,
                agent_output_path=agent_output_path,
                preview_output_path=preview_output_path,
                elapsed_seconds=round(elapsed, 3),
                warnings=warnings,
            )
        except PitchLineError as exc:
            elapsed = time.monotonic() - start_time
            log_event(
                logger,
                logging.ERROR,
                f"Pipeline failed: {exc.message}",
                run_id=active_run_id,
                stage=exc.stage or current_stage.value,
                input_path=config.source_video,
                model_path=config.model_path,
                elapsed_seconds=elapsed,
                error_type=type(exc).__name__,
            )
            raise


def run_pipeline(
    config: ProcessingConfig,
    *,
    progress_callback: ProgressCallback | None = None,
    cancel_check: CancelCheck | None = None,
    show_progress_bar: bool = False,
    run_id: str | None = None,
) -> PipelineResult:
    """Convenience function executing PitchLineService.run()."""
    return PitchLineService().run(
        config,
        progress_callback=progress_callback,
        cancel_check=cancel_check,
        show_progress_bar=show_progress_bar,
        run_id=run_id,
    )
