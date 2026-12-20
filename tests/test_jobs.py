"""Focused tests for JobManager lifecycle, cancellation, recovery, and stale-result prevention."""

from __future__ import annotations

import json
import time
from pathlib import Path

from pitchline.artifacts import ArtifactService
from pitchline.config import ProcessingConfig
from pitchline.exceptions import ProcessingCancelledError
from pitchline.jobs import JobManager
from pitchline.pipeline import PitchLineService
from pitchline.progress import PipelineStage
from pitchline.repository import PitchLineRepository
from pitchline.schemas import build_tracking_payload, write_json_atomic
from pitchline.worker import execute_job


def _make_inputs(tmp_path: Path) -> tuple[Path, Path]:
    video = tmp_path / "sample.mp4"
    video.write_bytes(b"fake-video")
    model = tmp_path / "yolo11n.pt"
    model.write_bytes(b"fake-weights")
    return video, model


def _fake_service(cancel_on_second_frame: bool = False) -> PitchLineService:
    def fake_video_processor(
        config: ProcessingConfig,
        *,
        run_id: str,
        progress_tracker,
        cancel_check,
        show_progress_bar: bool,
    ) -> dict:
        progress_tracker.emit(
            PipelineStage.LOADING_MODEL,
            10.0,
            frames_processed=0,
            total_frames=20,
            message="Loading model",
        )
        progress_tracker.emit(
            PipelineStage.DETECTING,
            40.0,
            frames_processed=10,
            total_frames=20,
            message="Detecting frame 10",
        )
        if cancel_on_second_frame:
            # Simulate cooperative cancellation requested mid-run
            Path(config.tracking_output_path).parent.joinpath(".cancel").write_text("cancel\n", encoding="utf-8")
        if cancel_check is not None and cancel_check():
            raise ProcessingCancelledError("Cancelled during frame detection.", stage="detecting")

        progress_tracker.emit(
            PipelineStage.TRACKING,
            75.0,
            frames_processed=20,
            total_frames=20,
            message="Tracking complete",
        )
        payload = build_tracking_payload(
            run_id=run_id,
            source_video_path=config.source_video,
            fps=30.0,
            width=1280,
            height=720,
            total_frames=20,
            analyzed_frames_limit=20,
            analyzed_duration_seconds=0.667,
            detection_interval=config.detect_every,
            model_path=config.model_path,
            device="cpu",
            person_class_id=0,
            ball_class_id=32,
            processing_config=config.to_dict(),
            records=[
                {
                    "frame": 0,
                    "timestamp_seconds": 0.0,
                    "players": [{"track_id": 4, "x": 10.0, "y": 20.0, "width": 20.0, "height": 50.0, "confidence": 0.85}],
                    "ball": [],
                },
                {
                    "frame": 5,
                    "timestamp_seconds": 0.167,
                    "players": [{"track_id": 4, "x": 16.0, "y": 28.0, "width": 20.0, "height": 50.0, "confidence": 0.90}],
                    "ball": [],
                },
            ],
        )
        write_json_atomic(config.tracking_output_path, payload)
        return payload

    return PitchLineService(video_processor=fake_video_processor)


def test_job_lifecycle_persists_progress_artifacts_results_and_highlights(tmp_path: Path) -> None:
    video, model = _make_inputs(tmp_path)
    repo = PitchLineRepository(tmp_path / "pitchline.db")
    artifacts = ArtifactService(tmp_path / "runtime")
    manager = JobManager(repo, artifacts, project_root=tmp_path)

    job = manager.create_job(
        source_video=video,
        model_path=model,
        match_title="League Fixture A",
        profile_name="balanced",
        analysis_only=True,
        device="cpu",
    )
    assert job["status"] == "queued"

    final_job = execute_job(repo.db_path, job["id"], service=_fake_service())
    assert final_job["status"] == "completed"
    assert final_job["progress"] == 100.0
    assert final_job["current_stage"] == "complete"

    view = manager.get_job_view(job["id"])
    assert view is not None
    assert view["result"] is not None
    assert view["result"]["unique_player_tracks"] == 1
    assert view["report"] is not None
    assert view["report"]["provider"] == "local-rules"
    assert len(view["highlights"]) == 1
    assert view["highlights"][0]["track_id"] == 4
    assert view["previous_successful_job"] is None

    artifact_kinds = {art["kind"] for art in view["artifacts"]}
    assert artifact_kinds == {"tracking", "metrics", "agent_results"}
    assert Path(job["tracking_output_path"]).exists()
    assert Path(job["metrics_output_path"]).exists()
    assert Path(job["agent_output_path"]).exists()
    assert len(view["events"]) >= 4


def test_cancel_job_during_processing_marks_cancelled_without_fake_results(tmp_path: Path) -> None:
    video, model = _make_inputs(tmp_path)
    repo = PitchLineRepository(tmp_path / "pitchline.db")
    artifacts = ArtifactService(tmp_path / "runtime")
    manager = JobManager(repo, artifacts, project_root=tmp_path)

    job = manager.create_job(source_video=video, model_path=model, analysis_only=True, device="cpu")
    final_job = execute_job(repo.db_path, job["id"], service=_fake_service(cancel_on_second_frame=True))

    assert final_job["status"] == "cancelled"
    assert final_job["error_type"] == "ProcessingCancelledError"

    view = manager.get_job_view(job["id"])
    assert view is not None
    assert view["result"] is None
    assert view["report"] is None
    assert view["highlights"] == []
    assert not Path(job["tracking_output_path"]).exists()
    assert not Path(job["metrics_output_path"]).exists()

    # Also test cancelling a queued job via JobManager directly
    queued_job = manager.create_job(source_video=video, model_path=model, analysis_only=True, device="cpu")
    cancelled_queued = manager.cancel_job(queued_job["id"])
    assert cancelled_queued["status"] == "cancelled"
    assert (Path(queued_job["job_dir"]) / ".cancel").exists()


def test_stale_result_prevention_when_new_job_fails_or_cancels(tmp_path: Path) -> None:
    """Ensure a failed or cancelled job NEVER exposes a previous successful job's metrics as its own."""
    video, model = _make_inputs(tmp_path)
    repo = PitchLineRepository(tmp_path / "pitchline.db")
    artifacts = ArtifactService(tmp_path / "runtime")
    manager = JobManager(repo, artifacts, project_root=tmp_path)

    # Job A succeeds
    job_a = manager.create_job(
        source_video=video,
        model_path=model,
        match_title="Successful Run A",
        analysis_only=True,
        device="cpu",
    )
    execute_job(repo.db_path, job_a["id"], service=_fake_service())
    time.sleep(0.02)

    # Job B fails (missing input video at execution time)
    missing_video = tmp_path / "deleted_or_missing.mp4"
    job_b = manager.create_job(
        source_video=missing_video,
        model_path=model,
        match_title="Failed Run B",
        analysis_only=True,
        device="cpu",
    )
    failed_b = execute_job(repo.db_path, job_b["id"], service=PitchLineService())
    assert failed_b["status"] == "failed"
    assert failed_b["error_type"] == "InputVideoError"

    view_b = manager.get_job_view(job_b["id"])
    assert view_b is not None
    assert view_b["job"]["status"] == "failed"
    assert view_b["result"] is None
    assert view_b["report"] is None
    assert view_b["highlights"] == []
    assert view_b["previous_successful_job"] is not None
    assert view_b["previous_successful_job"]["id"] == job_a["id"]

    # Job C is cancelled
    job_c = manager.create_job(
        source_video=video,
        model_path=model,
        match_title="Cancelled Run C",
        analysis_only=True,
        device="cpu",
    )
    cancelled_c = manager.cancel_job(job_c["id"])
    assert cancelled_c["status"] == "cancelled"

    view_c = manager.get_job_view(job_c["id"])
    assert view_c is not None
    assert view_c["result"] is None
    assert view_c["report"] is None
    assert view_c["previous_successful_job"]["id"] == job_a["id"]

    # Job A itself retains its valid completed results
    view_a = manager.get_job_view(job_a["id"])
    assert view_a is not None
    assert view_a["result"] is not None
    assert view_a["result"]["unique_player_tracks"] == 1


def test_recover_interrupted_jobs_marks_dead_worker_as_interrupted(tmp_path: Path) -> None:
    video, model = _make_inputs(tmp_path)
    repo = PitchLineRepository(tmp_path / "pitchline.db")
    artifacts = ArtifactService(tmp_path / "runtime")
    manager = JobManager(repo, artifacts, project_root=tmp_path)

    job = manager.create_job(source_video=video, model_path=model, analysis_only=True, device="cpu")
    # Simulate a worker that started with a dead PID and crashed before finishing
    repo.mark_job_running(job["id"], worker_pid=999999)

    recovered = manager.recover_interrupted_jobs()
    assert job["id"] in recovered

    updated = manager.get_job_status(job["id"])
    assert updated is not None
    assert updated["status"] == "interrupted"
    view = manager.get_job_view(job["id"])
    assert view is not None
    assert view["result"] is None
    assert view["report"] is None
