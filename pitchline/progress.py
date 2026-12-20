"""Progress reporting models and callbacks for PitchLine."""

from __future__ import annotations

import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable


class PipelineStage(str, Enum):
    """Canonical stages reported during a PitchLine processing run."""

    VALIDATING = "validating"
    LOADING_MODEL = "loading_model"
    DETECTING = "detecting"
    TRACKING = "tracking"
    WRITING_PREVIEW = "writing_preview"
    CALCULATING_METRICS = "calculating_metrics"
    GENERATING_REPORT = "generating_report"
    COMPLETE = "complete"


@dataclass(frozen=True)
class ProgressEvent:
    """Structured snapshot of pipeline progress."""

    stage: str
    percentage: float
    frames_processed: int
    total_frames: int
    elapsed_seconds: float
    eta_seconds: float | None
    message: str = ""
    run_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize the progress event to a plain dictionary."""
        return {
            "stage": self.stage,
            "percentage": self.percentage,
            "frames_processed": self.frames_processed,
            "total_frames": self.total_frames,
            "elapsed_seconds": self.elapsed_seconds,
            "eta_seconds": self.eta_seconds,
            "message": self.message,
            "run_id": self.run_id,
        }


ProgressCallback = Callable[[ProgressEvent], None]
CancelCheck = Callable[[], bool]


class ProgressTracker:
    """Computes elapsed/ETA timings and safely dispatches progress events."""

    def __init__(
        self,
        callback: ProgressCallback | None = None,
        *,
        run_id: str | None = None,
    ) -> None:
        self._callback = callback
        self._run_id = run_id
        self._start_time = time.monotonic()

    @property
    def elapsed_seconds(self) -> float:
        """Return elapsed monotonic seconds since tracker creation."""
        return max(0.0, time.monotonic() - self._start_time)

    def emit(
        self,
        stage: PipelineStage | str,
        percentage: float,
        *,
        frames_processed: int = 0,
        total_frames: int = 0,
        eta_seconds: float | None = None,
        message: str = "",
    ) -> ProgressEvent:
        """Create and optionally emit a ProgressEvent."""
        elapsed = self.elapsed_seconds
        clamped_pct = max(0.0, min(100.0, float(percentage)))

        computed_eta = eta_seconds
        if (
            computed_eta is None
            and frames_processed > 0
            and total_frames > frames_processed
            and elapsed > 0
        ):
            rate = frames_processed / elapsed
            if rate > 0:
                computed_eta = (total_frames - frames_processed) / rate

        stage_value = stage.value if isinstance(stage, PipelineStage) else str(stage)
        event = ProgressEvent(
            stage=stage_value,
            percentage=round(clamped_pct, 2),
            frames_processed=int(frames_processed),
            total_frames=int(total_frames),
            elapsed_seconds=round(elapsed, 3),
            eta_seconds=round(computed_eta, 2) if computed_eta is not None else None,
            message=message,
            run_id=self._run_id,
        )
        if self._callback is not None:
            self._callback(event)
        return event
