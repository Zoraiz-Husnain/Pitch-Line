"""Focused FastAPI backend tests for PitchLine Phase 4."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from pitchline.api import create_app
from pitchline.artifacts import ArtifactService
from pitchline.config import ProcessingConfig
from pitchline.jobs import JobManager
from pitchline.pipeline import PitchLineService
from pitchline.progress import PipelineStage
from pitchline.repository import PitchLineRepository
from pitchline.schemas import build_tracking_payload, write_json_atomic
from pitchline.worker import execute_job


def _setup_app(tmp_path: Path) -> tuple[TestClient, PitchLineRepository, JobManager, Path, Path]:
    video = tmp_path / "match.mp4"
    video.write_bytes(b"fake-video-stream")
    model = tmp_path / "yolo11n.pt"
    model.write_bytes(b"fake-weights")
    db_path = tmp_path / "runtime" / "pitchline.db"
    runtime_dir = tmp_path / "runtime"

    app = create_app(db_path=db_path, runtime_dir=runtime_dir, project_root=tmp_path)
    client = TestClient(app)
    repo = PitchLineRepository(db_path)
    manager = JobManager(repo, ArtifactService(runtime_dir), project_root=tmp_path)
    return client, repo, manager, video, model


def _run_fake_completed_job(repo: PitchLineRepository, manager: JobManager, video: Path, model: Path) -> str:
    def fake_processor(config: ProcessingConfig, *, run_id: str, progress_tracker, cancel_check, show_progress_bar: bool) -> dict:
        progress_tracker.emit(PipelineStage.TRACKING, 75.0, frames_processed=10, total_frames=10, message="Done")
        payload = build_tracking_payload(
            run_id=run_id,
            source_video_path=config.source_video,
            fps=30.0,
            width=1280,
            height=720,
            total_frames=10,
            analyzed_frames_limit=10,
            analyzed_duration_seconds=0.333,
            detection_interval=5,
            model_path=config.model_path,
            device="cpu",
            person_class_id=0,
            ball_class_id=32,
            processing_config=config.to_dict(),
            records=[
                {
                    "frame": 0,
                    "timestamp_seconds": 0.0,
                    "players": [{"track_id": 1, "x": 100.0, "y": 100.0, "width": 20.0, "height": 40.0, "confidence": 0.85}],
                    "ball": [{"track_id": 0, "x": 300.0, "y": 300.0, "width": 10.0, "height": 10.0, "confidence": 0.65}],
                },
                {
                    "frame": 5,
                    "timestamp_seconds": 0.167,
                    "players": [{"track_id": 1, "x": 125.0, "y": 100.0, "width": 20.0, "height": 40.0, "confidence": 0.55}],
                    "ball": [],
                },
            ],
        )
        write_json_atomic(config.tracking_output_path, payload)
        return payload

    job = manager.create_job(source_video=video, model_path=model, match_title="API Test Match", analysis_only=True, device="cpu")
    execute_job(repo.db_path, job["id"], service=PitchLineService(video_processor=fake_processor))
    return str(job["id"])


def test_api_completed_analysis_highlights_raw_and_exports(tmp_path: Path) -> None:
    client, repo, manager, video, model = _setup_app(tmp_path)
    job_id = _run_fake_completed_job(repo, manager, video, model)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["db_schema_version"] == 3

    analysis_res = client.get(f"/api/jobs/{job_id}/analysis")
    assert analysis_res.status_code == 200
    body = analysis_res.json()
    assert body["job"]["status"] == "completed"
    assert len(body["tracks"]) == 1
    assert body["ball"]["ball_detections"] == 1
    assert len(body["timeline_markers"]) >= 2
    assert any(ev["type"] == "confidence_drop" for ev in body["events"])
    assert body["exports"]["pdf"]["available"] is False
    assert body["exports"]["clip"]["available"] is False

    # Update highlight status, title, and note
    hl_id = body["highlights"][0]["id"]
    patch_res = client.patch(
        f"/api/jobs/{job_id}/highlights/{hl_id}",
        json={"review_status": "approved", "review_note": "Strong wing run", "title": "Wing Sprint"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["review_status"] == "approved"
    assert patch_res.json()["title"] == "Wing Sprint"
    assert patch_res.json()["review_note"] == "Strong wing run"

    # Raw endpoint redacts host filesystem paths
    raw_res = client.get(f"/api/jobs/{job_id}/raw")
    assert raw_res.status_code == 200
    raw_text = raw_res.text
    assert str(tmp_path) not in raw_text
    assert raw_res.json()["schema_version"] == "1.0.0"

    # Paginated frames
    frames_res = client.get(f"/api/jobs/{job_id}/tracking/frames?offset=0&limit=1")
    assert frames_res.status_code == 200
    assert frames_res.json()["total_records"] == 2
    assert len(frames_res.json()["records"]) == 1

    # Heatmap endpoint (players, track filter, ball, invalid subject)
    hm_players = client.get(f"/api/jobs/{job_id}/heatmap?subject=players&bins_x=24&bins_y=14")
    assert hm_players.status_code == 200
    hm_data = hm_players.json()
    assert hm_data["width"] == 1280
    assert hm_data["height"] == 720
    assert hm_data["total_positions"] == 2
    assert len(hm_data["cells"]) >= 1
    assert len(hm_data["points"]) == 2

    hm_track = client.get(f"/api/jobs/{job_id}/heatmap?subject=players&track_id=1")
    assert hm_track.status_code == 200
    assert hm_track.json()["total_positions"] == 2

    hm_ball = client.get(f"/api/jobs/{job_id}/heatmap?subject=ball")
    assert hm_ball.status_code == 200
    assert hm_ball.json()["total_positions"] == 1

    assert client.get(f"/api/jobs/{job_id}/heatmap?subject=referees").status_code == 400

    # Tactics endpoint degrades gracefully on a legacy run without shirt colours
    tactics_res = client.get(f"/api/jobs/{job_id}/tactics")
    assert tactics_res.status_code == 200
    tactics = tactics_res.json()
    assert tactics["teams"]["available"] is False
    assert tactics["possession"]["available"] is False
    assert tactics["mapping"]["mode"] in {"approximate", "unavailable"}
    assert "radar_frames" in tactics and "heatmaps" in tactics
    overlays = client.get(f"/api/jobs/{job_id}/tracking/overlays").json()
    assert "team" in overlays["frames"][0]["players"][0]

    # Match Q&A endpoint (falls back gracefully when Ollama is unavailable)
    chat_res = client.post(
        f"/api/jobs/{job_id}/chat",
        json={"question": "Which track moved the most?", "history": []},
    )
    assert chat_res.status_code == 200
    chat_body = chat_res.json()
    assert chat_body["provider"] in {"ollama", "local_fallback"}
    assert len(chat_body["answer"]) > 10

    # Exports
    assert client.get(f"/api/jobs/{job_id}/exports/json").status_code == 200
    assert client.get(f"/api/jobs/{job_id}/exports/csv").status_code == 200
    assert client.get(f"/api/jobs/{job_id}/exports/markdown").status_code == 200
    assert client.get(f"/api/jobs/{job_id}/exports/preview").status_code == 404
    assert client.get(f"/api/jobs/{job_id}/exports/pdf").status_code == 501
    assert client.get(f"/api/jobs/{job_id}/exports/clip").status_code == 501


def test_api_non_completed_missing_job_and_missing_artifact_states(tmp_path: Path) -> None:
    client, repo, manager, video, model = _setup_app(tmp_path)
    completed_id = _run_fake_completed_job(repo, manager, video, model)

    # Missing job
    assert client.get("/api/jobs/nonexistent-id/analysis").status_code == 404

    # Running job returns 409 and never exposes completed view
    running_job = manager.create_job(source_video=video, model_path=model, analysis_only=True, device="cpu")
    repo.mark_job_running(running_job["id"], worker_pid=12345)
    running_res = client.get(f"/api/jobs/{running_job['id']}/analysis")
    assert running_res.status_code == 409
    assert running_res.json()["detail"]["code"] == "job_running"
    assert running_res.json()["detail"]["previous_successful_job"]["id"] == completed_id

    # Cancelled job returns 409
    cancelled_job = manager.create_job(source_video=video, model_path=model, analysis_only=True, device="cpu")
    manager.cancel_job(cancelled_job["id"])
    assert client.get(f"/api/jobs/{cancelled_job['id']}/analysis").status_code == 409
    assert client.post(f"/api/jobs/{cancelled_job['id']}/chat", json={"question": "Summary"}).status_code == 409

    # Failed job returns 409
    failed_job = manager.create_job(source_video=tmp_path / "absent.mp4", model_path=model, analysis_only=True, device="cpu")
    execute_job(repo.db_path, failed_job["id"], service=PitchLineService())
    assert client.get(f"/api/jobs/{failed_job['id']}/analysis").status_code == 409

    # Missing tracking artifact for completed job returns 404 artifact_missing
    completed_job = repo.get_job(completed_id)
    assert completed_job is not None
    Path(completed_job["tracking_output_path"]).unlink()
    missing_art_res = client.get(f"/api/jobs/{completed_id}/analysis")
    assert missing_art_res.status_code == 404
    assert missing_art_res.json()["detail"]["code"] == "artifact_missing"
