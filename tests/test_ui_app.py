"""Focused tests for UI modules, quiet tactics-room constraints, and estimation helpers."""

from __future__ import annotations

import importlib
from pathlib import Path

from pitchline.jobs import PROCESSING_PROFILES, estimate_processing_info

ROOT = Path(__file__).resolve().parent.parent


def test_ui_files_have_no_emojis_and_include_flat_svg_logo() -> None:
    ui_files = [ROOT / "app.py", *sorted((ROOT / "pitchline" / "ui").rglob("*.py"))]
    forbidden_emojis = ["⚽", "🔥", "✨", "🚀", "📊", "🎯", "✅", "❌"]

    for file_path in ui_files:
        text = file_path.read_text(encoding="utf-8")
        for emoji in forbidden_emojis:
            assert emoji not in text, f"Unexpected emoji {emoji!r} in {file_path}"

    theme_text = (ROOT / "pitchline" / "ui" / "theme.py").read_text(encoding="utf-8")
    assert "<svg" in theme_text
    assert "PitchLine mark" in theme_text
    assert "linear-gradient" not in theme_text.lower()


def test_all_six_page_modules_import_cleanly() -> None:
    for module_name in (
        "pitchline.ui.pages.home",
        "pitchline.ui.pages.new_analysis",
        "pitchline.ui.pages.processing",
        "pitchline.ui.pages.workspace",
        "pitchline.ui.pages.reports",
        "pitchline.ui.pages.settings",
    ):
        mod = importlib.import_module(module_name)
        assert callable(getattr(mod, "render", None)), f"{module_name}.render must be callable"


def test_processing_profiles_and_workload_estimation() -> None:
    assert set(PROCESSING_PROFILES.keys()) == {"quick", "balanced", "detailed", "custom"}
    meta = {"readable": True, "fps": 30.0, "total_frames": 900}

    quick_est = estimate_processing_info(
        meta,
        detect_every=PROCESSING_PROFILES["quick"]["detect_every"],
        image_size=PROCESSING_PROFILES["quick"]["image_size"],
        max_seconds=10.0,
        render_preview=False,
    )
    detailed_est = estimate_processing_info(
        meta,
        detect_every=PROCESSING_PROFILES["detailed"]["detect_every"],
        image_size=PROCESSING_PROFILES["detailed"]["image_size"],
        max_seconds=10.0,
        render_preview=True,
    )

    assert quick_est["frames_to_scan"] == 300
    assert quick_est["sampled_detections"] == 60  # quick samples every 5 frames
    assert detailed_est["sampled_detections"] == 150  # detailed samples every 2 frames
    assert detailed_est["estimated_seconds"] > quick_est["estimated_seconds"]
