"""Explicit, actionable exception hierarchy for PitchLine."""

from __future__ import annotations


class PitchLineError(Exception):
    """Base exception for all PitchLine domain and pipeline failures."""

    def __init__(
        self,
        message: str,
        *,
        stage: str | None = None,
        hint: str | None = None,
    ) -> None:
        self.message = message
        self.stage = stage
        self.hint = hint
        super().__init__(self.to_user_message())

    def to_user_message(self) -> str:
        """Return a concise, user-facing error message without raw tracebacks."""
        if self.hint:
            return f"{self.message} {self.hint}".strip()
        return self.message


class ConfigValidationError(PitchLineError, ValueError):
    """Raised when processing configuration parameters fail validation."""


class InputVideoError(PitchLineError):
    """Raised when the input video path is missing, empty, or unreadable."""


class ModelLoadError(PitchLineError):
    """Raised when YOLO model weights are missing, unsupported, or fail to load."""


class VideoDecodeError(PitchLineError):
    """Raised when a video file cannot be decoded or has invalid stream metadata."""


class OutputWriteError(PitchLineError):
    """Raised when an output artifact path cannot be validated or written."""


class ProcessingCancelledError(PitchLineError):
    """Raised when processing is cancelled via the cancellation callback."""


class ReportGenerationError(PitchLineError):
    """Raised when report generation encounters an invalid state or response."""


class StorageError(PitchLineError):
    """Raised when reading or parsing stored JSON artifacts fails."""
