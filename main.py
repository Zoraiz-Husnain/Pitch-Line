"""PitchLine — Football Match Analysis & Automation Platform.

CLI entrypoint and backwards-compatible wrapper for Phase 1 detection & tracking.
"""

from __future__ import annotations

import argparse
import json
import sys

from pitchline.config import DEFAULT_BALL_CONFIDENCE, DEFAULT_DEVICE, ProcessingConfig
from pitchline.exceptions import PitchLineError
from pitchline.logging_utils import configure_logging
from pitchline.progress import CancelCheck, ProgressCallback, ProgressTracker
from pitchline.schemas import generate_run_id
from pitchline.video import (
    PERSON_CLASS_ID,
    SPORTS_BALL_CLASS_ID,
    build_annotators,
    make_label,
    process_video_with_config,
)


def process_video(
    source_video: str,
    output_video: str,
    model_path: str = "yolo11s.pt",
    confidence: float = 0.3,
    ball_confidence: float = DEFAULT_BALL_CONFIDENCE,
    iou_threshold: float = 0.5,
    detect_every: int = 5,
    image_size: int = 640,
    max_seconds: float | None = None,
    analysis_only: bool = False,
    data_output: str = "tracking_data.json",
    device: str = DEFAULT_DEVICE,
    progress_callback: ProgressCallback | None = None,
    cancel_check: CancelCheck | None = None,
    show_progress_bar: bool = True,
    pitch_calibration: list[dict] | None = None,
) -> dict:
    """Run sampled detection/tracking and optionally write an annotated video."""
    config = ProcessingConfig(
        source_video=source_video,
        model_path=model_path,
        confidence=confidence,
        ball_confidence=ball_confidence,
        iou_threshold=iou_threshold,
        detect_every=detect_every,
        image_size=image_size,
        max_seconds=max_seconds,
        analysis_only=analysis_only,
        preview_output_path=output_video,
        tracking_output_path=data_output,
        device=device,
        pitch_calibration=pitch_calibration,
    )
    config.validate()

    run_id = generate_run_id()
    tracker = ProgressTracker(callback=progress_callback, run_id=run_id)
    payload = process_video_with_config(
        config,
        run_id=run_id,
        progress_tracker=tracker,
        cancel_check=cancel_check,
        show_progress_bar=show_progress_bar,
    )
    print(f"[PitchLine] Tracking data saved to: {data_output}")
    if not analysis_only:
        print(f"[PitchLine] Output saved to: {output_video}")
    return payload


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for the video detection/tracking pipeline."""
    parser = argparse.ArgumentParser(
        description="PitchLine — Football tracking from match footage",
    )
    parser.add_argument(
        "source_video",
        help="Path to the input football match video",
    )
    parser.add_argument(
        "-o", "--output",
        default="output_tracked.mp4",
        help="Path for the annotated output video (default: output_tracked.mp4)",
    )
    parser.add_argument(
        "-m", "--model",
        default="yolo11s.pt",
        help="YOLO model weights (default: yolo11s.pt)",
    )
    parser.add_argument(
        "-c", "--confidence",
        type=float,
        default=0.3,
        help="Minimum detection confidence (default: 0.3)",
    )
    parser.add_argument(
        "--ball-confidence",
        type=float,
        default=DEFAULT_BALL_CONFIDENCE,
        help=f"Minimum ball detection confidence (default: {DEFAULT_BALL_CONFIDENCE})",
    )
    parser.add_argument("--iou", type=float, default=0.5, help="IoU threshold for NMS (default: 0.5)")
    parser.add_argument("--detect-every", type=int, default=5, help="Run detection every N frames")
    parser.add_argument("--imgsz", type=int, default=640, help="YOLO inference image size")
    parser.add_argument("--max-seconds", type=float, default=None, help="Limit processing duration")
    parser.add_argument("--analysis-only", action="store_true", help="Save tracking data without annotated video")
    parser.add_argument("--data-output", default="tracking_data.json", help="Tracking JSON output path")
    parser.add_argument("--device", default=DEFAULT_DEVICE, help="Inference device (auto, cpu, cuda, mps)")
    parser.add_argument(
        "--calibration",
        default=None,
        help='JSON file of 4+ points [{"pixel": [x, y], "pitch": [x_m, y_m]}] on the first analysed frame, '
        "for a true homography (otherwise pitch mapping is approximate)",
    )
    return parser.parse_args()


def main() -> int:
    """CLI entrypoint returning an OS exit code."""
    configure_logging()
    args = parse_args()
    try:
        process_video(
            source_video=args.source_video,
            output_video=args.output,
            model_path=args.model,
            confidence=args.confidence,
            ball_confidence=args.ball_confidence,
            iou_threshold=args.iou,
            detect_every=args.detect_every,
            image_size=args.imgsz,
            max_seconds=args.max_seconds,
            analysis_only=args.analysis_only,
            data_output=args.data_output,
            device=args.device,
            show_progress_bar=True,
            pitch_calibration=json.loads(open(args.calibration, encoding="utf-8").read()) if args.calibration else None,
        )
        return 0
    except PitchLineError as exc:
        print(f"[PitchLine Error] {exc.to_user_message()}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
