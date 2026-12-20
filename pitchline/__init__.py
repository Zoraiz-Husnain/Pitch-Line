"""PitchLine local-first football video analysis foundation package."""

from pitchline.config import MIN_IMAGE_SIZE, ProcessingConfig
from pitchline.exceptions import (
    ConfigValidationError,
    InputVideoError,
    ModelLoadError,
    OutputWriteError,
    PitchLineError,
    ProcessingCancelledError,
    ReportGenerationError,
    StorageError,
    VideoDecodeError,
)
from pitchline.pipeline import PipelineResult, PitchLineService, run_pipeline
from pitchline.progress import PipelineStage, ProgressCallback, ProgressEvent
from pitchline.schemas import (
    AGENT_SCHEMA_VERSION,
    METRICS_SCHEMA_VERSION,
    PIPELINE_VERSION,
    TRACKING_SCHEMA_VERSION,
)

__all__ = [
    "AGENT_SCHEMA_VERSION",
    "ConfigValidationError",
    "InputVideoError",
    "METRICS_SCHEMA_VERSION",
    "MIN_IMAGE_SIZE",
    "ModelLoadError",
    "OutputWriteError",
    "PIPELINE_VERSION",
    "PipelineResult",
    "PipelineStage",
    "PitchLineError",
    "PitchLineService",
    "ProcessingCancelledError",
    "ProcessingConfig",
    "ProgressCallback",
    "ProgressEvent",
    "ReportGenerationError",
    "StorageError",
    "TRACKING_SCHEMA_VERSION",
    "VideoDecodeError",
    "run_pipeline",
]
