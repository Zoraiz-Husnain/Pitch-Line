"""Focused tests for ProcessingConfig validation and error handling."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from pitchline.config import MIN_IMAGE_SIZE, ProcessingConfig
from pitchline.exceptions import (
    ConfigValidationError,
    InputVideoError,
    ModelLoadError,
    OutputWriteError,
)


def _make_sample_files(tmp_path: Path) -> tuple[Path, Path]:
    video = tmp_path / "sample.mp4"
    video.write_bytes(b"fake-video-bytes")
    model = tmp_path / "yolo11n.pt"
    model.write_bytes(b"fake-weights")
    return video, model


def test_valid_configuration_passes(tmp_path: Path) -> None:
    video, model = _make_sample_files(tmp_path)
    config = ProcessingConfig(
        source_video=video,
        model_path=model,
        confidence=0.35,
        iou_threshold=0.5,
        detect_every=5,
        image_size=640,
        max_seconds=15.0,
        analysis_only=True,
        tracking_output_path=tmp_path / "out" / "tracking.json",
        metrics_output_path=tmp_path / "out" / "metrics.json",
        agent_output_path=tmp_path / "out" / "agent.json",
        device="cpu",
    )
    config.validate()
    assert config.detect_every == 5
    assert config.image_size == 640
    assert config.resolve_device() == "cpu"


def test_missing_input_video_raises_input_video_error(tmp_path: Path) -> None:
    _, model = _make_sample_files(tmp_path)
    config = ProcessingConfig(
        source_video=tmp_path / "does_not_exist.mp4",
        model_path=model,
        analysis_only=True,
        tracking_output_path=tmp_path / "tracking.json",
    )
    with pytest.raises(InputVideoError) as exc_info:
        config.validate()
    assert "not found" in exc_info.value.to_user_message().lower()


def test_invalid_model_path_and_extension_raise_model_load_error(tmp_path: Path) -> None:
    video, _ = _make_sample_files(tmp_path)
    missing_model = ProcessingConfig(
        source_video=video,
        model_path=tmp_path / "missing.pt",
        analysis_only=True,
        tracking_output_path=tmp_path / "tracking.json",
    )
    with pytest.raises(ModelLoadError):
        missing_model.validate()

    bad_ext = tmp_path / "weights.txt"
    bad_ext.write_text("not weights", encoding="utf-8")
    wrong_ext_config = ProcessingConfig(
        source_video=video,
        model_path=bad_ext,
        analysis_only=True,
        tracking_output_path=tmp_path / "tracking.json",
    )
    with pytest.raises(ModelLoadError):
        wrong_ext_config.validate()


@pytest.mark.parametrize("bad_interval", [0, -1, -10, 1.5, True])
def test_invalid_detection_interval_rejected_without_mutation(tmp_path: Path, bad_interval) -> None:
    video, model = _make_sample_files(tmp_path)
    config = ProcessingConfig(
        source_video=video,
        model_path=model,
        detect_every=bad_interval,
        analysis_only=True,
        tracking_output_path=tmp_path / "tracking.json",
    )
    with pytest.raises(ConfigValidationError):
        config.validate()
    assert config.detect_every == bad_interval


@pytest.mark.parametrize("bad_imgsz", [0, -320, 64, MIN_IMAGE_SIZE - 1, False])
def test_invalid_image_size_rejected_without_mutation(tmp_path: Path, bad_imgsz) -> None:
    video, model = _make_sample_files(tmp_path)
    config = ProcessingConfig(
        source_video=video,
        model_path=model,
        image_size=bad_imgsz,
        analysis_only=True,
        tracking_output_path=tmp_path / "tracking.json",
    )
    with pytest.raises(ConfigValidationError):
        config.validate()
    assert config.image_size == bad_imgsz


@pytest.mark.parametrize("field,value", [
    ("confidence", 0.0),
    ("confidence", -0.2),
    ("confidence", 1.2),
    ("confidence", float("nan")),
    ("iou_threshold", 0.0),
    ("iou_threshold", 1.5),
    ("max_seconds", 0.0),
    ("max_seconds", -5.0),
    ("device", "tpu"),
])
def test_invalid_numeric_and_device_fields(tmp_path: Path, field: str, value) -> None:
    video, model = _make_sample_files(tmp_path)
    kwargs = {
        "source_video": video,
        "model_path": model,
        "analysis_only": True,
        "tracking_output_path": tmp_path / "tracking.json",
        field: value,
    }
    config = ProcessingConfig(**kwargs)
    with pytest.raises(ConfigValidationError):
        config.validate()


def test_unwritable_output_paths_raise_output_write_error(tmp_path: Path) -> None:
    video, model = _make_sample_files(tmp_path)

    # Target is an existing directory
    existing_dir = tmp_path / "folder"
    existing_dir.mkdir()
    dir_target = ProcessingConfig(
        source_video=video,
        model_path=model,
        analysis_only=True,
        tracking_output_path=existing_dir,
    )
    with pytest.raises(OutputWriteError):
        dir_target.validate()

    # Parent path is an existing file
    file_parent = tmp_path / "not_a_dir"
    file_parent.write_text("file", encoding="utf-8")
    bad_parent = ProcessingConfig(
        source_video=video,
        model_path=model,
        analysis_only=True,
        tracking_output_path=file_parent / "tracking.json",
    )
    with pytest.raises(OutputWriteError):
        bad_parent.validate()

    # Existing read-only target file
    readonly_file = tmp_path / "readonly.json"
    readonly_file.write_text("{}", encoding="utf-8")
    os.chmod(readonly_file, stat.S_IREAD)
    try:
        readonly_cfg = ProcessingConfig(
            source_video=video,
            model_path=model,
            analysis_only=True,
            tracking_output_path=readonly_file,
        )
        with pytest.raises(OutputWriteError):
            readonly_cfg.validate()
    finally:
        os.chmod(readonly_file, stat.S_IWRITE | stat.S_IREAD)
