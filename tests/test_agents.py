"""Focused tests for deterministic agents, schema output, and Ollama fallback."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import requests

from pitchline.agents_engine import answer_match_question, build_qa_prompt, run_agents, run_agents_from_metrics
from pitchline.exceptions import StorageError
from pitchline.schemas import AGENT_SCHEMA_VERSION, DEFAULT_LIMITATIONS


def _sample_metrics(with_players: bool = True) -> dict:
    players = (
        [
            {"track_id": 8, "visible_samples": 10, "visible_seconds_estimate": 1.67, "movement_pixels": 120.5, "average_confidence": 0.72},
            {"track_id": 3, "visible_samples": 8, "visible_seconds_estimate": 1.33, "movement_pixels": 60.0, "average_confidence": 0.68},
        ]
        if with_players
        else []
    )
    return {
        "schema_version": "1.0.0",
        "run_id": "run-test-123",
        "metrics": {
            "duration_seconds": 10.0,
            "frames_analyzed": 60,
            "detection_interval": 5,
            "unique_player_tracks": len(players),
            "ball_visibility_percent": 15.0 if with_players else 0.0,
            "ball_detections": 9 if with_players else 0,
            "ball_average_confidence": 0.45 if with_players else 0.0,
            "players": players,
        },
        "limitations": list(DEFAULT_LIMITATIONS),
        "warnings": [],
    }


def test_deterministic_agents_with_ollama_disabled(tmp_path: Path) -> None:
    out_file = tmp_path / "agent_results.json"
    result = run_agents_from_metrics(_sample_metrics(), output_path=out_file, use_ollama=False)

    assert result["schema_version"] == AGENT_SCHEMA_VERSION
    assert result["run_id"] == "run-test-123"
    assert result["provider"] == "local-rules"
    assert result["model"] is None
    assert result["generated_at"].endswith("Z")
    assert result["fallback"]["used"] is False
    assert "10.0 seconds" in result["summary"]
    assert "Track #8" in result["summary"]
    assert len(result["candidate_highlights"]) == 2
    assert result["evidence"]["top_movement_track"] == 8
    assert result["limitations"] == DEFAULT_LIMITATIONS
    assert "ollama_report" not in result
    assert out_file.exists()


def test_deterministic_agents_empty_players() -> None:
    result = run_agents_from_metrics(_sample_metrics(with_players=False), use_ollama=False)

    assert result["provider"] == "local-rules"
    assert result["candidate_highlights"] == []
    assert result["evidence"]["top_movement_track"] is None
    assert "0 unique player tracks" in result["summary"]


def test_ollama_success_uses_metrics_only_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict = {}

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"response": "Concise grounded report based on supplied metrics."}

    def fake_post(url: str, json: dict, timeout: float):
        captured["url"] = url
        captured["json"] = json
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr("pitchline.agents_engine.requests.post", fake_post)

    result = run_agents_from_metrics(
        _sample_metrics(),
        use_ollama=True,
        ollama_model="qwen2.5:0.5b",
        ollama_base_url="http://localhost:11434",
    )

    assert captured["url"] == "http://localhost:11434/api/generate"
    assert captured["json"]["model"] == "qwen2.5:0.5b"
    assert captured["json"]["stream"] is False
    # Prompt contains metrics but never raw tracking frame coordinates/boxes
    assert "unique_player_tracks" in captured["json"]["prompt"]
    assert '"records"' not in captured["json"]["prompt"]
    assert result["provider"] == "ollama"
    assert result["model"] == "qwen2.5:0.5b"
    assert result["ollama_report"] == "Concise grounded report based on supplied metrics."
    assert result["fallback"]["used"] is False


def test_ollama_unavailable_triggers_local_fallback(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def failing_post(url: str, json: dict, timeout: float):
        raise requests.ConnectionError("Connection refused to localhost:11434")

    monkeypatch.setattr("pitchline.agents_engine.requests.post", failing_post)

    metrics_path = tmp_path / "metrics.json"
    metrics_path.write_text(json.dumps(_sample_metrics()), encoding="utf-8")
    out_path = tmp_path / "agent_results.json"

    result = run_agents(metrics_path, output_path=out_path, use_ollama=True, ollama_model="qwen2.5:0.5b")

    assert result["provider"] == "local-rules-fallback"
    assert result["model"] is None
    assert result["fallback"]["used"] is True
    assert result["fallback"]["reason"] == "ollama_unavailable"
    assert result["fallback"]["requested_model"] == "qwen2.5:0.5b"
    assert "Connection refused" in result["ollama_error"]
    assert result["match_analysis_agent"]["evidence"]["top_movement_track"] == 8
    assert len(result["candidate_highlights"]) == 2


def test_ollama_empty_response_triggers_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    class EmptyResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"response": "   "}

    monkeypatch.setattr("pitchline.agents_engine.requests.post", lambda *a, **kw: EmptyResponse())
    result = run_agents_from_metrics(_sample_metrics(), use_ollama=True)

    assert result["provider"] == "local-rules-fallback"
    assert result["fallback"]["used"] is True
    assert "empty response" in result["ollama_error"].lower()


def test_missing_metrics_file_raises_storage_error(tmp_path: Path) -> None:
    with pytest.raises(StorageError):
        run_agents(tmp_path / "missing_metrics.json", tmp_path / "out.json")


def test_qa_prompt_is_grounded_and_answer_match_question_supports_ollama_and_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    highlights = [
        {
            "rank": 1,
            "title": "High movement Track #8",
            "track_id": 8,
            "start_seconds": 0.5,
            "end_seconds": 3.0,
            "movement_pixels": 420.5,
            "review_status": "pending_review",
        }
    ]
    prompt = build_qa_prompt(
        "Which track moved most?",
        _sample_metrics(),
        highlights,
        history=[{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Ready."}],
    )
    assert "unique_player_tracks" in prompt
    assert '"records"' not in prompt
    assert "USER_QUESTION: Which track moved most?" in prompt

    class FakeOk:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"response": "Track #8 had the most movement at 420.5 px."}

    monkeypatch.setattr("pitchline.agents_engine.requests.post", lambda *a, **kw: FakeOk())
    ok_res = answer_match_question(
        question="Which track moved most?",
        metrics=_sample_metrics(),
        highlights=highlights,
        ollama_model="qwen2.5:0.5b",
    )
    assert ok_res["provider"] == "ollama"
    assert ok_res["model"] == "qwen2.5:0.5b"
    assert ok_res["fallback_used"] is False
    assert "420.5 px" in ok_res["answer"]

    def failing_post(*_a, **_kw):
        raise requests.ConnectionError("Ollama down")

    monkeypatch.setattr("pitchline.agents_engine.requests.post", failing_post)
    fb_res = answer_match_question(
        question="How many goals were scored?",
        metrics=_sample_metrics(),
        highlights=highlights,
    )
    assert fb_res["provider"] == "local_fallback"
    assert fb_res["fallback_used"] is True
    assert "does not detect goals" in fb_res["answer"].lower()
