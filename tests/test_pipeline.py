"""Focused tests for PitchLineService orchestration, progress events, logging, and error handling."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from pitchline.config import ProcessingConfig
from pitchline.exceptions import (
    InputVideoError,
    ProcessingCancelledError,
    VideoDecodeError,
)
from pitchline.pipeline import PitchLineService
from pitchline.progress import PipelineStage, ProgressEvent
from pitchline.schemas import build_tracking_payload, write_json_atomic
from pitchline.video import read_video_info


def _make_config(tmp_path: Path) -> ProcessingConfig:
    video = tmp_path / "match.mp4"
    video.write_bytes(b"sample-video")
    model = tmp_path / "yolo11n.pt"
    model.write_bytes(b"weights")
    return ProcessingConfig(
        source_video=video,
        model_path=model,
        detect_every=5,
        image_size=640,
        max_seconds=5.0,
        analysis_only=True,
        tracking_output_path=tmp_path / "tracking.json",
        metrics_output_path=tmp_path / "metrics.json",
        agent_output_path=tmp_path / "agents.json",
        device="cpu",
        use_ollama=False,
    )


def test_pipeline_service_orchestrates_stages_and_persists_outputs(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    config = _make_config(tmp_path)
    events: list[ProgressEvent] = []

    def fake_video_processor(
        cfg: ProcessingConfig,
        *,
        run_id: str,
        progress_tracker,
        cancel_check,
        show_progress_bar: bool,
    ) -> dict:
        progress_tracker.emit(PipelineStage.LOADING_MODEL, 10.0, frames_processed=0, total_frames=10, message="load")
        progress_tracker.emit(PipelineStage.DETECTING, 40.0, frames_processed=5, total_frames=10, message="detect")
        progress_tracker.emit(PipelineStage.TRACKING, 75.0, frames_processed=10, total_frames=10, message="track")
        payload = build_tracking_payload(
            run_id=run_id,
            source_video_path=cfg.source_video,
            fps=30.0,
            width=1280,
            height=720,
            total_frames=10,
            analyzed_frames_limit=10,
            analyzed_duration_seconds=0.333,
            detection_interval=cfg.detect_every,
            model_path=cfg.model_path,
            device="cpu",
            person_class_id=0,
            ball_class_id=32,
            processing_config=cfg.to_dict(),
            records=[
                {
                    "frame": 0,
                    "timestamp_seconds": 0.0,
                    "players": [{"track_id": 1, "x": 10.0, "y": 10.0, "width": 20.0, "height": 50.0, "confidence": 0.8}],
                    "ball": [],
                },
                {
                    "frame": 5,
                    "timestamp_seconds": 0.167,
                    "players": [{"track_id": 1, "x": 16.0, "y": 18.0, "width": 20.0, "height": 50.0, "confidence": 0.9}],
                    "ball": [],
                },
            ],
        )
        write_json_atomic(cfg.tracking_output_path, payload)
        return payload

    logger = logging.getLogger("pitchline")
    logger.propagate = True
    try:
        with caplog.at_level(logging.INFO, logger="pitchline"):
            result = PitchLineService(video_processor=fake_video_processor).run(
                config,
                progress_callback=events.append,
                run_id="run-orch-01",
            )
    finally:
        logger.propagate = False

    assert result.run_id == "run-orch-01"
    assert result.tracking_output_path.exists()
    assert result.metrics_output_path is not None and result.metrics_output_path.exists()
    assert result.agent_output_path is not None and result.agent_output_path.exists()
    assert result.preview_output_path is None

    # All 3 persisted artifacts carry the same run_id
    assert json.loads(result.tracking_output_path.read_text(encoding="utf-8"))["run_id"] == "run-orch-01"
    assert json.loads(result.metrics_output_path.read_text(encoding="utf-8"))["run_id"] == "run-orch-01"
    assert json.loads(result.agent_output_path.read_text(encoding="utf-8"))["run_id"] == "run-orch-01"

    stages = [event.stage for event in events]
    assert stages == [
        PipelineStage.VALIDATING.value,
        PipelineStage.LOADING_MODEL.value,
        PipelineStage.DETECTING.value,
        PipelineStage.TRACKING.value,
        PipelineStage.CALCULATING_METRICS.value,
        PipelineStage.GENERATING_REPORT.value,
        PipelineStage.COMPLETE.value,
    ]
    assert events[-1].percentage == 100.0
    assert events[-1].eta_seconds == 0.0

    # Structured log records include run_id, stage, input_path, model_path, elapsed_s
    log_text = "\n".join(record.getMessage() for record in caplog.records)
    assert "run_id=run-orch-01" in log_text
    assert "input_path=" in log_text
    assert "model_path=" in log_text
    assert "elapsed_s=" in log_text


def test_pipeline_cancellation_raises_processing_cancelled_error(tmp_path: Path) -> None:
    config = _make_config(tmp_path)
    service = PitchLineService(video_processor=lambda *a, **kw: {})

    with pytest.raises(ProcessingCancelledError):
        service.run(config, cancel_check=lambda: True)


def test_pipeline_invalid_config_raises_before_processing(tmp_path: Path) -> None:
    config = _make_config(tmp_path)
    config.source_video = tmp_path / "missing.mp4"

    called = False

    def should_not_run(*args, **kwargs):
        nonlocal called
        called = True
        return {}

    with pytest.raises(InputVideoError):
        PitchLineService(video_processor=should_not_run).run(config)
    assert called is False


def test_corrupt_video_raises_video_decode_error(tmp_path: Path) -> None:
    bad_video = tmp_path / "corrupt.mp4"
    bad_video.write_bytes(b"definitely-not-a-valid-mp4")

    with pytest.raises(VideoDecodeError):
        read_video_info(bad_video)
