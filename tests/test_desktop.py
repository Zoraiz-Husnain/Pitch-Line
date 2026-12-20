"""Focused tests for PitchLine desktop mode, SPA serving, and launcher helpers."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from pitchline import desktop
from pitchline.api import create_app
from pitchline.desktop_icon import ensure_desktop_icon


def test_fastapi_serves_built_spa_and_preserves_api_404(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<!doctype html><html><body>PitchLine SPA</body></html>", encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('pitchline');", encoding="utf-8")

    app = create_app(
        db_path=tmp_path / "runtime" / "pitchline.db",
        runtime_dir=tmp_path / "runtime",
        project_root=tmp_path,
        frontend_dist_dir=dist_dir,
    )
    client = TestClient(app)

    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert "PitchLine SPA" in root_resp.text

    route_resp = client.get("/analysis/job_demo_123")
    assert route_resp.status_code == 200
    assert "PitchLine SPA" in route_resp.text

    asset_resp = client.get("/assets/app.js")
    assert asset_resp.status_code == 200
    assert "pitchline" in asset_resp.text

    api_missing = client.get("/api/nonexistent-endpoint")
    assert api_missing.status_code == 404
    assert api_missing.json()["detail"]["code"] == "not_found"


def test_ensure_desktop_icon_generates_ico(tmp_path: Path) -> None:
    icon_path = ensure_desktop_icon(tmp_path / "pitchline.ico")
    assert icon_path.is_file()
    assert icon_path.stat().st_size > 500


def test_find_available_port_returns_usable_port() -> None:
    port = desktop.find_available_port("127.0.0.1", preferred=0)
    assert isinstance(port, int)
    assert port > 0


def test_ensure_ollama_running_handles_online_missing_and_spawn() -> None:
    online_resp = MagicMock(status_code=200)
    with patch("pitchline.desktop.requests.get", return_value=online_resp):
        res = desktop.ensure_ollama_running("http://127.0.0.1:11434")
    assert res["available"] is True
    assert res["started_by_launcher"] is False

    with (
        patch("pitchline.desktop.requests.get", side_effect=OSError("offline")),
        patch("pitchline.desktop.find_ollama_binary", return_value=None),
    ):
        missing = desktop.ensure_ollama_running("http://127.0.0.1:11434", wait_seconds=0.05)
    assert missing["available"] is False
    assert missing["binary"] is None

    call_count = {"n": 0}

    def fake_get(*_args: object, **_kwargs: object) -> MagicMock:
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise OSError("not yet started")
        return MagicMock(status_code=200)

    with (
        patch("pitchline.desktop.requests.get", side_effect=fake_get),
        patch("pitchline.desktop.find_ollama_binary", return_value="ollama"),
        patch("pitchline.desktop.subprocess.Popen") as popen_mock,
    ):
        started = desktop.ensure_ollama_running("http://127.0.0.1:11434", wait_seconds=1.0)
    assert started["available"] is True
    assert started["started_by_launcher"] is True
    popen_mock.assert_called_once()
