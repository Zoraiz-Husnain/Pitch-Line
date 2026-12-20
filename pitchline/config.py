"""Typed processing configuration and strict validation for PitchLine."""

from __future__ import annotations

import math
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pitchline.exceptions import (
    ConfigValidationError,
    InputVideoError,
    ModelLoadError,
    OutputWriteError,
)

MIN_IMAGE_SIZE = 160
SUPPORTED_MODEL_EXTENSIONS = {
    ".pt",
    ".onnx",
    ".engine",
    ".torchscript",
    ".tflite",
    ".mlpackage",
    ".openvino",
}

DEFAULT_MODEL_PATH = "yolo11s.pt"
DEFAULT_CONFIDENCE = 0.3
DEFAULT_BALL_CONFIDENCE = 0.08
DEFAULT_IOU_THRESHOLD = 0.5
DEFAULT_DETECT_EVERY = 5
DEFAULT_IMAGE_SIZE = 640
DEFAULT_DEVICE = "auto"
DEFAULT_OLLAMA_MODEL = "qwen2.5:0.5b"
DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_OLLAMA_TIMEOUT = 120.0

_DEVICE_PATTERN = re.compile(r"^(auto|cpu|mps|cuda(:\d+)?)$")
_INVALID_PATH_CHARS = set('<>|?*')


def _is_real_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_real_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _has_illegal_windows_chars(path: Path) -> bool:
    # Inspect parts after the drive/root anchor (so "C:\" is allowed, while ":" in filenames is flagged).
    parts = path.parts[1:] if path.drive or path.root else path.parts
    for part in parts:
        if any(ch in _INVALID_PATH_CHARS for ch in part) or ":" in part:
            return True
    return False


def _validate_output_path(raw_path: str | Path | None, label: str) -> Path:
    if raw_path is None or (isinstance(raw_path, str) and not raw_path.strip()):
        raise OutputWriteError(
            f"{label} must be a non-empty file path.",
            stage="validating",
            hint="Provide a valid writable output file path.",
        )

    path = Path(raw_path)
    if _has_illegal_windows_chars(path):
        raise OutputWriteError(
            f"{label} contains invalid path characters: {path}",
            stage="validating",
            hint="Remove illegal characters (<, >, :, |, ?, *) from the output filename.",
        )

    if path.exists():
        if path.is_dir():
            raise OutputWriteError(
                f"{label} points to an existing directory, not a file: {path}",
                stage="validating",
                hint="Specify a file path inside the directory instead.",
            )
        try:
            with open(path, "a", encoding="utf-8"):
                pass
        except OSError as exc:
            raise OutputWriteError(
                f"{label} is not writable: {path} ({exc})",
                stage="validating",
                hint="Check file permissions or choose a different output location.",
            ) from exc
        return path

    # Walk up to the nearest existing ancestor directory and test creating a probe file.
    ancestor = path.parent
    while ancestor and not ancestor.exists():
        parent = ancestor.parent
        if parent == ancestor:
            break
        ancestor = parent

    if not ancestor.exists() or not ancestor.is_dir():
        raise OutputWriteError(
            f"{label} cannot be created because parent path is invalid or is a file: {path.parent}",
            stage="validating",
            hint="Choose an output path inside an existing writable directory.",
        )

    try:
        with tempfile.NamedTemporaryFile(
            dir=ancestor,
            prefix=".pitchline_write_test_",
            delete=True,
        ):
            pass
    except OSError as exc:
        raise OutputWriteError(
            f"{label} directory is not writable: {ancestor} ({exc})",
            stage="validating",
            hint="Verify folder permissions or select another output directory.",
        ) from exc

    return path


@dataclass
class ProcessingConfig:
    """Typed, validated configuration for a PitchLine processing run."""

    source_video: str | Path
    model_path: str | Path = DEFAULT_MODEL_PATH
    confidence: float = DEFAULT_CONFIDENCE
    ball_confidence: float = DEFAULT_BALL_CONFIDENCE
    iou_threshold: float = DEFAULT_IOU_THRESHOLD
    detect_every: int = DEFAULT_DETECT_EVERY
    image_size: int = DEFAULT_IMAGE_SIZE
    max_seconds: float | None = None
    analysis_only: bool = False
    preview_output_path: str | Path | None = "output_tracked.mp4"
    tracking_output_path: str | Path = "tracking_data.json"
    metrics_output_path: str | Path | None = None
    agent_output_path: str | Path | None = None
    preview_max_seconds: float | None = None
    device: str = DEFAULT_DEVICE
    use_ollama: bool = False
    ollama_model: str = DEFAULT_OLLAMA_MODEL
    ollama_base_url: str = DEFAULT_OLLAMA_BASE_URL
    ollama_timeout: float = DEFAULT_OLLAMA_TIMEOUT
    # Optional [{"pixel": [x, y], "pitch": [x_m, y_m]}, ...] (4+ points, first analysed frame) for a true homography.
    pitch_calibration: list[dict[str, Any]] | None = None

    def validate(self) -> None:
        """Validate configuration parameters and paths without mutating invalid values."""
        if not _is_real_int(self.detect_every) or self.detect_every < 1:
            raise ConfigValidationError(
                f"Invalid detection interval: {self.detect_every!r}. Must be an integer >= 1.",
                stage="validating",
                hint="Set detect_every to 1 or greater (e.g. 5).",
            )

        if not _is_real_int(self.image_size) or self.image_size < MIN_IMAGE_SIZE:
            raise ConfigValidationError(
                f"Invalid image size: {self.image_size!r}. Minimum supported size is {MIN_IMAGE_SIZE}.",
                stage="validating",
                hint=f"Set image_size to {MIN_IMAGE_SIZE} or higher (e.g. 480 or 640).",
            )

        if not _is_real_number(self.confidence) or not (0.0 < float(self.confidence) <= 1.0):
            raise ConfigValidationError(
                f"Invalid confidence threshold: {self.confidence!r}. Must be in (0.0, 1.0].",
                stage="validating",
                hint="Use a confidence value between 0.05 and 1.0 (default: 0.3).",
            )

        if not _is_real_number(self.ball_confidence) or not (0.0 < float(self.ball_confidence) <= 1.0):
            raise ConfigValidationError(
                f"Invalid ball confidence threshold: {self.ball_confidence!r}. Must be in (0.0, 1.0].",
                stage="validating",
                hint="Use a ball confidence value between 0.03 and 1.0 (default: 0.08).",
            )

        if not _is_real_number(self.iou_threshold) or not (0.0 < float(self.iou_threshold) <= 1.0):
            raise ConfigValidationError(
                f"Invalid IoU threshold: {self.iou_threshold!r}. Must be in (0.0, 1.0].",
                stage="validating",
                hint="Use an IoU threshold between 0.1 and 1.0 (default: 0.5).",
            )

        if self.max_seconds is not None:
            if not _is_real_number(self.max_seconds) or float(self.max_seconds) <= 0.0:
                raise ConfigValidationError(
                    f"Invalid maximum duration: {self.max_seconds!r}. Must be > 0 when set.",
                    stage="validating",
                    hint="Provide a positive number of seconds or None for full video.",
                )

        if self.preview_max_seconds is not None:
            if not _is_real_number(self.preview_max_seconds) or float(self.preview_max_seconds) <= 0.0:
                raise ConfigValidationError(
                    f"Invalid preview duration: {self.preview_max_seconds!r}. Must be > 0 when set.",
                    stage="validating",
                    hint="Provide a positive preview duration in seconds or None.",
                )

        if not isinstance(self.device, str) or not _DEVICE_PATTERN.match(self.device.strip()):
            raise ConfigValidationError(
                f"Invalid device selection: {self.device!r}.",
                stage="validating",
                hint="Supported devices: 'auto', 'cpu', 'mps', 'cuda', or 'cuda:<index>'.",
            )

        if not _is_real_number(self.ollama_timeout) or float(self.ollama_timeout) <= 0.0:
            raise ConfigValidationError(
                f"Invalid Ollama timeout: {self.ollama_timeout!r}. Must be > 0.",
                stage="validating",
            )

        if self.use_ollama and (not isinstance(self.ollama_model, str) or not self.ollama_model.strip()):
            raise ConfigValidationError(
                "Ollama reporting is enabled, but ollama_model is empty.",
                stage="validating",
                hint="Provide an installed Ollama model name (e.g. qwen2.5:0.5b).",
            )

        if self.pitch_calibration is not None:
            from pitchline.tactics import validate_calibration

            try:
                validate_calibration(self.pitch_calibration)
            except ValueError as exc:
                raise ConfigValidationError(
                    f"Invalid pitch calibration: {exc}",
                    stage="validating",
                    hint="Give 4+ spread-out pitch markings as {'pixel': [x, y], 'pitch': [x_m, y_m]}.",
                ) from exc
        if self.source_video is None or (isinstance(self.source_video, str) and not self.source_video.strip()):
            raise InputVideoError(
                "No input video path was provided.",
                stage="validating",
                hint="Select a match video file or provide a valid video path.",
            )

        source = Path(self.source_video)
        if not source.exists():
            raise InputVideoError(
                f"Input video not found: {source}",
                stage="validating",
                hint="Verify the video file path exists before running analysis.",
            )
        if not source.is_file():
            raise InputVideoError(
                f"Input video path is not a file: {source}",
                stage="validating",
                hint="Provide a path to a video file rather than a directory.",
            )

        if self.model_path is None or (isinstance(self.model_path, str) and not self.model_path.strip()):
            raise ModelLoadError(
                "No YOLO model path was provided.",
                stage="validating",
                hint=f"Provide a valid weights file (default: {DEFAULT_MODEL_PATH}).",
            )

        model = Path(self.model_path)
        if not model.exists() or not model.is_file():
            raise ModelLoadError(
                f"YOLO model file not found: {model}",
                stage="validating",
                hint="Ensure the model weights file (e.g. yolo11s.pt) exists on disk.",
            )
        if model.suffix.lower() not in SUPPORTED_MODEL_EXTENSIONS:
            raise ModelLoadError(
                f"Unsupported model file extension '{model.suffix}' for {model}.",
                stage="validating",
                hint=f"Supported model extensions: {', '.join(sorted(SUPPORTED_MODEL_EXTENSIONS))}.",
            )

        _validate_output_path(self.tracking_output_path, "Tracking output path")
        if not self.analysis_only:
            _validate_output_path(self.preview_output_path, "Preview video output path")
        if self.metrics_output_path is not None:
            _validate_output_path(self.metrics_output_path, "Metrics output path")
        if self.agent_output_path is not None:
            _validate_output_path(self.agent_output_path, "Agent output path")

    def resolve_device(self) -> str:
        """Resolve 'auto' to an available compute device or verify requested device."""
        normalized = self.device.strip()
        if normalized == "auto":
            try:
                import torch

                return "cuda" if torch.cuda.is_available() else "cpu"
            except Exception:
                return "cpu"

        if normalized.startswith("cuda"):
            try:
                import torch

                cuda_ok = bool(torch.cuda.is_available())
            except Exception as exc:
                raise ModelLoadError(
                    f"CUDA device '{normalized}' requested, but PyTorch CUDA check failed: {exc}",
                    stage="loading_model",
                    hint="Use device='cpu' or device='auto'.",
                ) from exc
            if not cuda_ok:
                raise ModelLoadError(
                    f"CUDA device '{normalized}' requested, but CUDA is not available on this machine.",
                    stage="loading_model",
                    hint="Use device='cpu' or device='auto'.",
                )

        return normalized

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation of the configuration."""
        return {
            "source_video": str(self.source_video),
            "model_path": str(self.model_path),
            "confidence": float(self.confidence),
            "ball_confidence": float(self.ball_confidence),
            "iou_threshold": float(self.iou_threshold),
            "detect_every": int(self.detect_every),
            "image_size": int(self.image_size),
            "max_seconds": float(self.max_seconds) if self.max_seconds is not None else None,
            "analysis_only": bool(self.analysis_only),
            "preview_output_path": str(self.preview_output_path) if self.preview_output_path is not None else None,
            "tracking_output_path": str(self.tracking_output_path),
            "metrics_output_path": str(self.metrics_output_path) if self.metrics_output_path is not None else None,
            "agent_output_path": str(self.agent_output_path) if self.agent_output_path is not None else None,
            "preview_max_seconds": (
                float(self.preview_max_seconds) if self.preview_max_seconds is not None else None
            ),
            "device": self.device,
            "use_ollama": bool(self.use_ollama),
            "ollama_model": self.ollama_model,
            "ollama_base_url": self.ollama_base_url,
            "ollama_timeout": float(self.ollama_timeout),
            "pitch_calibration": self.pitch_calibration,
        }
