"""Video detection, tracking, and optional annotation engine for PitchLine."""

from __future__ import annotations

import logging
import time
from contextlib import nullcontext
from pathlib import Path
from typing import Any, Callable

import numpy as np
from tqdm import tqdm

from pitchline.config import ProcessingConfig
from pitchline.exceptions import (
    ModelLoadError,
    OutputWriteError,
    ProcessingCancelledError,
    VideoDecodeError,
)
from pitchline.logging_utils import get_logger, log_event
from pitchline.progress import CancelCheck, PipelineStage, ProgressTracker
from pitchline.schemas import build_tracking_payload, generate_run_id, write_json_atomic
from pitchline.tactics import CameraMotionEstimator, estimate_grass_color, extract_jersey_color

# COCO class IDs relevant to football
PERSON_CLASS_ID = 0
SPORTS_BALL_CLASS_ID = 32

logger = get_logger("video")


def build_annotators() -> dict[str, Any]:
    """Create all supervision annotators used for rendering."""
    import supervision as sv

    return {
        "box": sv.BoxAnnotator(thickness=2),
        "label": sv.LabelAnnotator(
            text_scale=0.5,
            text_thickness=1,
            text_padding=5,
        ),
        "trace": sv.TraceAnnotator(
            position=sv.Position.BOTTOM_CENTER,
            trace_length=15,
            thickness=2,
        ),
        "ball_triangle": sv.TriangleAnnotator(
            base=20,
            height=15,
        ),
    }


def make_label(class_id: int, tracker_id: int | None, confidence: float) -> str:
    """Build a display label for a detection."""
    tag = "Ball" if class_id == SPORTS_BALL_CLASS_ID else "Player"
    if tracker_id is not None and tracker_id >= 0:
        tag += f" #{tracker_id}"
    return f"{tag} {confidence:.0%}"


def annotate_frame(frame: Any, player_dets: Any, ball_dets: Any, annotators: dict[str, Any]) -> Any:
    """Draw player boxes, traces, labels and the ball marker on a copy of ``frame``."""
    annotated = frame.copy()
    annotated = annotators["box"].annotate(scene=annotated, detections=player_dets)
    annotated = annotators["trace"].annotate(scene=annotated, detections=player_dets)
    player_labels = [
        make_label(cid, tid, conf)
        for cid, tid, conf in zip(player_dets.class_id, player_dets.tracker_id, player_dets.confidence)
    ]
    annotated = annotators["label"].annotate(scene=annotated, detections=player_dets, labels=player_labels)
    annotated = annotators["ball_triangle"].annotate(scene=annotated, detections=ball_dets)
    ball_labels = [
        make_label(cid, tid, conf)
        for cid, tid, conf in zip(ball_dets.class_id, ball_dets.tracker_id, ball_dets.confidence)
    ]
    return annotators["label"].annotate(scene=annotated, detections=ball_dets, labels=ball_labels)


BALL_MAX_SPEED_FRAME_WIDTHS_PER_S = 1.2  # a hard shot crosses roughly a broadcast frame per second
BALL_CONFIDENT = 0.35
BALL_WEAK = 0.25
BALL_MEMORY_S = 1.0


def select_ball(
    ball_dets: Any, last_ball: tuple[int, float, float] | None, frame_index: int, fps: float, frame_width: int
) -> tuple[Any, tuple[int, float, float] | None]:
    """Keep at most one ball per frame and reject implausible jumps from low-confidence false positives.

    A candidate far from the last accepted ball is only accepted when it is confident; after
    ``BALL_MEMORY_S`` without a ball any candidate is accepted again.
    """
    import numpy as np

    if len(ball_dets) == 0:
        return ball_dets, last_ball
    centres = (ball_dets.xyxy[:, :2] + ball_dets.xyxy[:, 2:]) / 2.0
    conf = ball_dets.confidence
    if last_ball is not None and (frame_index - last_ball[0]) / fps <= BALL_MEMORY_S:
        elapsed = max(1, frame_index - last_ball[0]) / fps
        max_jump = BALL_MAX_SPEED_FRAME_WIDTHS_PER_S * frame_width * elapsed + 20.0
        dist = np.hypot(centres[:, 0] - last_ball[1], centres[:, 1] - last_ball[2])
        # Weak detections are trusted only close to where the ball just was; reaching further needs a
        # reasonably confident detection, and only a confident one may jump anywhere.
        plausible = (dist <= 0.3 * max_jump) | ((dist <= max_jump) & (conf >= BALL_WEAK)) | (conf >= BALL_CONFIDENT)
        if not plausible.any():
            return ball_dets[np.zeros(len(ball_dets), dtype=bool)], last_ball
        score = np.where(plausible, conf - 0.5 * dist / max_jump, -np.inf)
    else:
        score = conf.astype(float)
    best = int(np.argmax(score))
    chosen = ball_dets[[best]]
    return chosen, (frame_index, float(centres[best, 0]), float(centres[best, 1]))


def interpolate_detections(prev: Any, nxt: Any, alpha: float) -> Any:
    """Linearly interpolate boxes of tracks present in both ``prev`` and ``nxt`` (matched by tracker_id).

    Tracks only in ``prev`` are kept for the first half of the gap, tracks only in ``nxt`` appear for
    the second half, so boxes never freeze in place or pop in late.
    """
    import numpy as np

    prev_ids = {int(t): i for i, t in enumerate(prev.tracker_id)} if len(prev) else {}
    next_ids = {int(t): i for i, t in enumerate(nxt.tracker_id)} if len(nxt) else {}
    boxes, ids, confs, classes = [], [], [], []
    for tid in sorted(set(prev_ids) | set(next_ids)):
        if tid in prev_ids and tid in next_ids:
            a, b = prev_ids[tid], next_ids[tid]
            boxes.append(prev.xyxy[a] * (1 - alpha) + nxt.xyxy[b] * alpha)
            confs.append(float(nxt.confidence[b]))
            classes.append(int(nxt.class_id[b]))
        elif tid in prev_ids and alpha < 0.5:
            a = prev_ids[tid]
            boxes.append(prev.xyxy[a]); confs.append(float(prev.confidence[a])); classes.append(int(prev.class_id[a]))
        elif tid in next_ids and alpha >= 0.5:
            b = next_ids[tid]
            boxes.append(nxt.xyxy[b]); confs.append(float(nxt.confidence[b])); classes.append(int(nxt.class_id[b]))
        else:
            continue
        ids.append(tid)
    import supervision as sv

    return sv.Detections(
        xyxy=np.array(boxes, dtype=np.float32).reshape(-1, 4),
        confidence=np.array(confs, dtype=np.float32),
        class_id=np.array(classes, dtype=int),
        tracker_id=np.array(ids, dtype=int),
    )


def read_video_info(source_video: str | Path) -> Any:
    """Read and validate video metadata using supervision."""
    import supervision as sv

    source_path = Path(source_video)
    try:
        video_info = sv.VideoInfo.from_video_path(video_path=str(source_path))
    except Exception as exc:
        raise VideoDecodeError(
            f"Unable to read video metadata from '{source_path}': {exc}",
            stage=PipelineStage.VALIDATING.value,
            hint="Verify the file is a valid, uncorrupted MP4, MOV, AVI, or MKV video.",
        ) from exc

    if (
        getattr(video_info, "fps", 0) <= 0
        or getattr(video_info, "width", 0) <= 0
        or getattr(video_info, "height", 0) <= 0
        or getattr(video_info, "total_frames", 0) <= 0
    ):
        raise VideoDecodeError(
            f"Video '{source_path}' has invalid stream dimensions or frame rate.",
            stage=PipelineStage.VALIDATING.value,
            hint="Re-encode or verify the video contains a valid video stream.",
        )

    return video_info


def load_yolo_model(model_path: str | Path) -> Any:
    """Load a YOLO model from disk and translate errors into ModelLoadError."""
    from ultralytics import YOLO

    path = Path(model_path)
    try:
        return YOLO(str(path))
    except Exception as exc:
        raise ModelLoadError(
            f"Failed to load YOLO model '{path}': {exc}",
            stage=PipelineStage.LOADING_MODEL.value,
            hint="Check that the weights file is intact and compatible with ultralytics.",
        ) from exc


def _check_cancelled(cancel_check: CancelCheck | None, stage: str, run_id: str) -> None:
    if cancel_check is not None and cancel_check():
        raise ProcessingCancelledError(
            "Video processing was cancelled by the caller.",
            stage=stage,
            hint="Re-run analysis when ready.",
        )


def process_video_with_config(
    config: ProcessingConfig,
    *,
    run_id: str | None = None,
    progress_tracker: ProgressTracker | None = None,
    cancel_check: CancelCheck | None = None,
    show_progress_bar: bool = False,
    model_loader: Callable[[str | Path], Any] | None = None,
) -> dict[str, Any]:
    """Execute sampled YOLO detection and independent player/ball ByteTrack tracking."""
    import supervision as sv
    from trackers import BoTSORTTracker, ByteTrackTracker, GIoU

    config.validate()
    active_run_id = run_id or generate_run_id()
    tracker = progress_tracker or ProgressTracker(run_id=active_run_id)
    source = Path(config.source_video)
    model_path = Path(config.model_path)
    device = config.resolve_device()

    video_info = read_video_info(source)
    if config.max_seconds is None:
        max_frames = int(video_info.total_frames)
    else:
        max_frames = min(
            int(video_info.total_frames),
            max(1, int(float(config.max_seconds) * float(video_info.fps))),
        )

    if config.preview_max_seconds is None:
        preview_max_frames = max_frames
    else:
        preview_max_frames = min(
            max_frames,
            max(1, int(float(config.preview_max_seconds) * float(video_info.fps))),
        )

    _check_cancelled(cancel_check, PipelineStage.LOADING_MODEL.value, active_run_id)

    tracker.emit(
        PipelineStage.LOADING_MODEL,
        5.0,
        frames_processed=0,
        total_frames=max_frames,
        message=f"Loading YOLO model {model_path.name}",
    )
    model_start = time.monotonic()
    log_event(
        logger,
        logging.INFO,
        "Loading YOLO model",
        run_id=active_run_id,
        stage=PipelineStage.LOADING_MODEL.value,
        input_path=source,
        model_path=model_path,
        device=device,
    )
    loader = model_loader or load_yolo_model
    model = loader(model_path)
    _check_cancelled(cancel_check, PipelineStage.LOADING_MODEL.value, active_run_id)
    log_event(
        logger,
        logging.INFO,
        "YOLO model loaded",
        run_id=active_run_id,
        stage=PipelineStage.LOADING_MODEL.value,
        input_path=source,
        model_path=model_path,
        elapsed_seconds=time.monotonic() - model_start,
        video_resolution=f"{video_info.width}x{video_info.height}",
        fps=video_info.fps,
        max_frames=max_frames,
        detect_every=config.detect_every,
    )

    # BoT-SORT with camera-motion compensation keeps IDs stable while the broadcast camera pans;
    # GIoU still matches boxes that no longer overlap after a few skipped frames.
    player_tracker = BoTSORTTracker(
        track_activation_threshold=config.confidence,
        high_conf_det_threshold=max(float(config.confidence), 0.5),
        lost_track_buffer=int(video_info.fps * 3),
        frame_rate=float(video_info.fps) / config.detect_every,
        minimum_iou_threshold_first_assoc=0.05,
        iou=GIoU(),
    )
    ball_tracker = ByteTrackTracker(
        track_activation_threshold=config.ball_confidence,
        lost_track_buffer=int(video_info.fps * 5),
        minimum_iou_threshold=0.05,
        minimum_consecutive_frames=1,
        frame_rate=video_info.fps,
    )

    camera_estimator = CameraMotionEstimator()
    annotators = build_annotators() if not config.analysis_only else None
    frames = sv.get_video_frames_generator(source_path=str(source))
    records: list[dict[str, Any]] = []

    preview_path = Path(config.preview_output_path) if config.preview_output_path is not None else None
    if not config.analysis_only:
        if preview_path is None:
            raise OutputWriteError(
                "Preview output path is required when analysis_only is False.",
                stage=PipelineStage.WRITING_PREVIEW.value,
            )
        try:
            preview_path.parent.mkdir(parents=True, exist_ok=True)
            sink_context = sv.VideoSink(target_path=str(preview_path), video_info=video_info)
        except Exception as exc:
            raise OutputWriteError(
                f"Failed to open preview video output '{preview_path}': {exc}",
                stage=PipelineStage.WRITING_PREVIEW.value,
                hint="Verify disk space, permissions, and video codec availability.",
            ) from exc
    else:
        sink_context = nullcontext()

    detect_start = time.monotonic()
    frames_processed = 0
    pending_frames: list[tuple[int, Any]] = []
    last_ball: tuple[int, float, float] | None = None  # (frame_index, cx, cy) of the last accepted ball
    previous_annotation: tuple[int, Any, Any] | None = None  # (frame_index, player_dets, ball_dets)

    def write_preview(sink: Any, frame_index: int, image: Any) -> None:
        try:
            sink.write_frame(frame=image)
        except Exception as exc:
            raise OutputWriteError(
                f"Failed writing frame {frame_index} to preview video '{preview_path}': {exc}",
                stage=PipelineStage.WRITING_PREVIEW.value,
            ) from exc

    def flush_pending(sink: Any, nxt: tuple[int, Any, Any] | None) -> None:
        """Annotate buffered skipped frames with boxes interpolated between two detections."""
        for idx, image in pending_frames:
            if previous_annotation is None:
                write_preview(sink, idx, image)
                continue
            p_idx, p_players, p_ball = previous_annotation
            if nxt is None:
                players, ball = p_players, p_ball
            else:
                n_idx, n_players, n_ball = nxt
                alpha = (idx - p_idx) / max(1, n_idx - p_idx)
                players = interpolate_detections(p_players, n_players, alpha)
                ball = interpolate_detections(p_ball, n_ball, alpha)
            write_preview(sink, idx, annotate_frame(image, players, ball, annotators))
        pending_frames.clear()
    try:
        with sink_context as sink:
            frame_iter = (
                tqdm(frames, total=max_frames, desc="Processing")
                if show_progress_bar
                else frames
            )
            for frame_index, frame in enumerate(frame_iter):
                if frame_index >= max_frames:
                    break
                _check_cancelled(cancel_check, PipelineStage.DETECTING.value, active_run_id)
                frames_processed = frame_index + 1

                if frame_index % config.detect_every != 0:
                    if not config.analysis_only and frame_index < preview_max_frames:
                        # Held until the next detection so boxes can be interpolated onto it.
                        pending_frames.append((frame_index, frame))
                    continue

                pct = 10.0 + (70.0 * (frame_index + 1) / max(1, max_frames))
                tracker.emit(
                    PipelineStage.DETECTING,
                    pct,
                    frames_processed=frame_index + 1,
                    total_frames=max_frames,
                    message=f"Detecting objects in frame {frame_index + 1}/{max_frames}",
                )

                inference_conf = min(float(config.confidence), float(config.ball_confidence))
                try:
                    results = model(
                        frame,
                        verbose=False,
                        conf=inference_conf,
                        iou=config.iou_threshold,
                        imgsz=config.image_size,
                        device=device,
                    )[0]
                except Exception as exc:
                    raise ModelLoadError(
                        f"YOLO inference failed on frame {frame_index}: {exc}",
                        stage=PipelineStage.DETECTING.value,
                        hint="Try a smaller image_size, cpu device, or verify the weights file.",
                    ) from exc

                detections = sv.Detections.from_ultralytics(results)

                tracker.emit(
                    PipelineStage.TRACKING,
                    pct,
                    frames_processed=frame_index + 1,
                    total_frames=max_frames,
                    message=f"Updating player and ball trackers at frame {frame_index + 1}/{max_frames}",
                )

                player_raw = detections[
                    (detections.class_id == PERSON_CLASS_ID)
                    & (detections.confidence >= float(config.confidence))
                ]
                player_dets = player_tracker.update(player_raw, frame)
                player_dets = player_dets[player_dets.tracker_id != -1]

                ball_mask = (
                    (detections.class_id == SPORTS_BALL_CLASS_ID)
                    & (detections.confidence >= float(config.ball_confidence))
                )
                if len(detections) > 0 and ball_mask.any():
                    widths = detections.xyxy[:, 2] - detections.xyxy[:, 0]
                    heights = detections.xyxy[:, 3] - detections.xyxy[:, 1]
                    ball_mask = ball_mask & (widths <= video_info.width * 0.12) & (heights <= video_info.height * 0.12)
                ball_raw = detections[ball_mask]
                ball_dets = ball_tracker.update(ball_raw)
                ball_dets = ball_dets[ball_dets.tracker_id != -1]
                # Sampled fast balls often have zero IoU across skipped frames, so retain top detection if tracker drops it.
                if len(ball_dets) == 0 and len(ball_raw) > 0:
                    best_idx = int(ball_raw.confidence.argmax())
                    ball_dets = ball_raw[[best_idx]]
                    ball_dets.tracker_id = np.array([0])
                ball_dets, last_ball = select_ball(ball_dets, last_ball, frame_index, float(video_info.fps), video_info.width)

                grass_lab = estimate_grass_color(frame) if len(player_dets) else None
                camera_affine, camera_segment = camera_estimator.update(frame, player_dets.xyxy)
                records.append(
                    {
                        "frame": frame_index,
                        "timestamp_seconds": round(frame_index / video_info.fps, 3),
                        "camera": camera_affine,
                        "camera_segment": camera_segment,
                        "players": [
                            {
                                "track_id": int(tid),
                                "x": float(box[0]),
                                "y": float(box[1]),
                                "width": float(box[2] - box[0]),
                                "height": float(box[3] - box[1]),
                                "confidence": float(conf),
                                "color": extract_jersey_color(frame, box, grass_lab),
                            }
                            for box, tid, conf in zip(
                                player_dets.xyxy,
                                player_dets.tracker_id,
                                player_dets.confidence,
                            )
                        ],
                        "ball": [
                            {
                                "track_id": int(tid),
                                "x": float(box[0]),
                                "y": float(box[1]),
                                "width": float(box[2] - box[0]),
                                "height": float(box[3] - box[1]),
                                "confidence": float(conf),
                            }
                            for box, tid, conf in zip(
                                ball_dets.xyxy,
                                ball_dets.tracker_id,
                                ball_dets.confidence,
                            )
                        ],
                    }
                )

                if not config.analysis_only and annotators is not None and frame_index < preview_max_frames:
                    tracker.emit(
                        PipelineStage.WRITING_PREVIEW,
                        pct,
                        frames_processed=frame_index + 1,
                        total_frames=max_frames,
                        message=f"Rendering annotated frame {frame_index + 1}/{max_frames}",
                    )
                    current = (frame_index, player_dets, ball_dets)
                    flush_pending(sink, current)
                    write_preview(sink, frame_index, annotate_frame(frame, player_dets, ball_dets, annotators))
                    previous_annotation = current
            if not config.analysis_only and annotators is not None:
                flush_pending(sink, None)
    except (ProcessingCancelledError, ModelLoadError, OutputWriteError, VideoDecodeError):
        raise
    except Exception as exc:
        raise VideoDecodeError(
            f"Video frame decoding failed while reading '{source}': {exc}",
            stage=PipelineStage.DETECTING.value,
            hint="Verify the video file is not truncated or encoded with an unsupported codec.",
        ) from exc

    analyzed_duration_seconds = round(max_frames / float(video_info.fps), 3)
    payload = build_tracking_payload(
        run_id=active_run_id,
        source_video_path=source,
        fps=float(video_info.fps),
        width=int(video_info.width),
        height=int(video_info.height),
        total_frames=int(video_info.total_frames),
        analyzed_frames_limit=max_frames,
        analyzed_duration_seconds=analyzed_duration_seconds,
        detection_interval=config.detect_every,
        model_path=model_path,
        device=device,
        person_class_id=PERSON_CLASS_ID,
        ball_class_id=SPORTS_BALL_CLASS_ID,
        processing_config=config.to_dict(),
        records=records,
    )

    _check_cancelled(cancel_check, PipelineStage.TRACKING.value, active_run_id)
    write_json_atomic(config.tracking_output_path, payload)
    log_event(
        logger,
        logging.INFO,
        "Video detection and tracking finished",
        run_id=active_run_id,
        stage=PipelineStage.TRACKING.value,
        input_path=source,
        model_path=model_path,
        elapsed_seconds=time.monotonic() - detect_start,
        frames_processed=frames_processed,
        sampled_records=len(records),
        tracking_output=str(config.tracking_output_path),
    )
    return payload
