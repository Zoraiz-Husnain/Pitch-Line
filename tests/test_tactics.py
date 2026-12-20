"""Tests for tactical analytics: teams, pitch mapping, physical metrics, possession and pitch control."""

from __future__ import annotations

import numpy as np

from pitchline.tactics import OTHER_TEAM, assign_teams, extract_jersey_color

WHITE = [235, 235, 235]
RED = [200, 30, 40]
YELLOW = [230, 220, 20]


def _player(track_id: int, x: float, y: float, color: list[int] | None, *, h: float = 60.0) -> dict:
    return {"track_id": track_id, "x": x, "y": y, "width": h / 2.5, "height": h, "confidence": 0.9, "color": color}


def _tracking(records: list[dict], *, fps: float = 25.0, width: int = 1280, height: int = 720) -> dict:
    return {
        "source_video": {"fps": fps, "width": width, "height": height},
        "fps": fps,
        "width": width,
        "height": height,
        "detection_interval": 5,
        "processing_config": {},
        "records": records,
    }


def _jitter(color: list[int], seed: int) -> list[int]:
    rng = np.random.default_rng(seed)
    return [int(np.clip(c + rng.integers(-12, 13), 0, 255)) for c in color]


def team_tracking() -> dict:
    records = []
    for i in range(6):
        players = [_player(t, 100 + 80 * t, 300, _jitter(WHITE, t * 10 + i)) for t in range(1, 6)]
        players += [_player(t, 100 + 80 * t, 400, _jitter(RED, t * 10 + i)) for t in range(6, 11)]
        players.append(_player(99, 640, 350, _jitter(YELLOW, i)))
        records.append({"frame": i * 5, "timestamp_seconds": i * 0.2, "players": players, "ball": []})
    return _tracking(records)


def test_assign_teams_splits_by_shirt_colour_and_flags_referee():
    result = assign_teams(team_tracking())
    assert result["available"] is True
    teams = result["track_teams"]
    assert {teams[t] for t in range(1, 6)} == {0}  # white is lighter -> Team A
    assert {teams[t] for t in range(6, 11)} == {1}
    assert teams[99] == OTHER_TEAM
    assert result["teams"][0]["track_count"] == 5
    assert result["teams"][1]["track_count"] == 5


def test_assign_teams_unavailable_without_colours():
    tracking = _tracking([{"frame": 0, "players": [_player(1, 0, 0, None)], "ball": []}])
    result = assign_teams(tracking)
    assert result["available"] is False
    assert result["reason"]


def test_extract_jersey_color_ignores_grass():
    frame = np.zeros((100, 100, 3), dtype=np.uint8)
    frame[:] = (40, 160, 40)  # BGR grass
    frame[30:60, 40:60] = (40, 40, 210)  # BGR red shirt
    rgb = extract_jersey_color(frame, [30, 20, 70, 100])
    assert rgb is not None
    assert rgb[0] > 150 and rgb[1] < 80  # red dominates once grass is masked


# --- Feature 2: field mapping ------------------------------------------------

from pitchline.tactics import (  # noqa: E402
    CameraMotionEstimator,
    PitchTransform,
    compute_physical_metrics,
    compute_pitch_control,
    compute_possession,
    compute_tactical_analysis,
    compute_team_heatmaps,
    validate_calibration,
)
import pytest  # noqa: E402

# Pixel (x, y) == pitch metres * 10: a trivially checkable homography.
CALIBRATION = [
    {"pixel": [0, 0], "pitch": [0, 0]},
    {"pixel": [1050, 0], "pitch": [105, 0]},
    {"pixel": [1050, 680], "pitch": [105, 68]},
    {"pixel": [0, 680], "pitch": [0, 68]},
]


def test_homography_maps_calibrated_pixels_to_metres():
    transform = PitchTransform(_tracking([]), CALIBRATION)
    assert transform.mode == "homography"
    x, y = transform.to_pitch(525, 340)
    assert x == pytest.approx(52.5, abs=1e-6) and y == pytest.approx(34.0, abs=1e-6)


def test_calibration_validation_rejects_too_few_points():
    with pytest.raises(ValueError):
        validate_calibration(CALIBRATION[:3])


def test_approximate_mode_uses_player_height_for_scale():
    # Constant 60 px players => 1.8 m / 60 px = 0.03 m/px laterally.
    records = [{"frame": 0, "timestamp_seconds": 0.0, "players": [_player(t, 100 * t, 400, None) for t in range(12)], "ball": []}]
    transform = PitchTransform(_tracking(records))
    assert transform.mode == "approximate"
    (x1, _), (x2, _) = transform.to_pitch(640, 460), transform.to_pitch(740, 460)
    assert x2 - x1 == pytest.approx(3.0, rel=1e-6)


def test_camera_estimator_recovers_pan():
    rng = np.random.default_rng(0)
    texture = (rng.random((800, 1600)) * 255).astype(np.uint8)
    import cv2

    texture = cv2.GaussianBlur(texture, (5, 5), 0)
    frame_a = cv2.cvtColor(texture[:720, :1280], cv2.COLOR_GRAY2BGR)
    frame_b = cv2.cvtColor(texture[:720, 20:1300], cv2.COLOR_GRAY2BGR)  # camera panned right by 20 px
    est = CameraMotionEstimator()
    est.update(frame_a, [])
    affine, segment = est.update(frame_b, [])
    assert segment == 0
    assert affine[0][2] == pytest.approx(20.0, abs=0.5)  # current x + 20 == reference x


# --- Feature 3: physical metrics ---------------------------------------------


def _positions(track_points: dict[int, list[tuple[float, float, float]]], teams: dict[int, int] | None = None):
    frames: dict[float, list] = {}
    for tid, pts in track_points.items():
        for t, x, y in pts:
            frames.setdefault(t, []).append({"track_id": tid, "team": (teams or {}).get(tid), "x": x, "y": y})
    return [{"frame": int(t * 25), "timestamp_seconds": t, "segment": 0, "players": ps, "ball": None} for t, ps in sorted(frames.items())]


def test_constant_speed_player_distance_and_speed():
    # 5 m/s (18 km/h) for 4 seconds, sampled every 0.2 s.
    pts = [(i * 0.2, 10 + i * 1.0, 30.0) for i in range(21)]
    stats = compute_physical_metrics(_positions({1: pts}))[1]
    assert stats["top_speed_kmh"] == pytest.approx(18.0, abs=0.5)
    assert stats["avg_speed_kmh"] == pytest.approx(18.0, abs=0.5)
    assert stats["distance_m"] == pytest.approx(20.0, abs=2.5)  # smoothing trims the ends slightly


def test_impossible_jump_is_ignored():
    pts = [(i * 0.2, 10.0, 30.0) for i in range(10)] + [(2.0 + i * 0.2, 60.0, 30.0) for i in range(10)]
    stats = compute_physical_metrics(_positions({1: pts}))[1]
    assert stats["top_speed_kmh"] < 1.0
    assert stats["distance_m"] < 1.0


# --- Feature 4: possession ---------------------------------------------------


def test_possession_goes_to_nearest_team_and_carries_forward():
    def rec(i, ball_x):
        players = [_player(1, 100, 300, WHITE), _player(2, 700, 300, RED)]
        ball = [{"track_id": 0, "x": ball_x, "y": 350, "width": 8, "height": 8, "confidence": 0.5}] if ball_x else []
        return {"frame": i, "timestamp_seconds": i * 0.2, "players": players, "ball": ball}

    # foot of player 1 ~ (112, 360); of player 2 ~ (712, 360)
    records = [rec(0, 110), rec(1, 110), rec(2, None), rec(3, 400), rec(4, 710)]
    result = compute_possession(_tracking(records), {1: 0, 2: 1})
    assert result["samples"] == [4, 1]  # loose ball (400) and missing ball keep Team A in possession
    assert result["percent"] == [80.0, 20.0]
    assert result["controlled_samples"] == 3


# --- Feature 6: pitch control & heatmaps --------------------------------------


def test_pitch_control_splits_pitch_between_symmetric_teams():
    frame = _positions({1: [(0.0, 26.25, 34.0)], 2: [(0.0, 78.75, 34.0)]}, {1: 0, 2: 1})
    control = compute_pitch_control(frame)
    assert control["available"] is True
    assert control["percent"][0] == pytest.approx(50.0, abs=3.0)


def test_team_heatmaps_bin_by_team():
    frames = _positions({1: [(0.0, 2.0, 2.0), (0.2, 2.0, 2.0)], 2: [(0.0, 100.0, 60.0)]}, {1: 0, 2: 1})
    heat = compute_team_heatmaps(frames)
    assert heat["teams"][0][0][0] == 2
    assert heat["teams"][1][-2][-1] == 1
    assert heat["max_count"] == 2


def test_full_tactical_analysis_on_synthetic_match():
    analysis = compute_tactical_analysis(team_tracking())
    assert analysis["teams"]["available"] is True
    assert analysis["mapping"]["mode"] == "approximate"
    assert analysis["mapping"]["camera_compensated"] is False
    assert any("camera" in w for w in analysis["warnings"])
    assert analysis["pitch_control"]["available"] is True
    assert len(analysis["positions"]) == 6


# --- Tracking / preview helpers ----------------------------------------------

import supervision as sv  # noqa: E402

from pitchline.video import interpolate_detections, select_ball  # noqa: E402


def _dets(boxes, ids, conf=None):
    return sv.Detections(
        xyxy=np.array(boxes, dtype=np.float32).reshape(-1, 4),
        confidence=np.array(conf or [0.9] * len(ids), dtype=np.float32),
        class_id=np.zeros(len(ids), dtype=int),
        tracker_id=np.array(ids, dtype=int),
    )


def test_interpolate_detections_moves_shared_tracks():
    prev = _dets([[0, 0, 10, 20], [100, 0, 110, 20]], [1, 2])
    nxt = _dets([[20, 0, 30, 20], [300, 0, 310, 20]], [1, 3])
    mid = interpolate_detections(prev, nxt, 0.25)
    assert list(mid.tracker_id) == [1, 2]  # track 3 not shown before halfway
    assert mid.xyxy[0][0] == pytest.approx(5.0)
    empty = interpolate_detections(_dets([], []), _dets([], []), 0.5)
    assert len(empty) == 0 and empty.tracker_id is not None


def test_select_ball_rejects_weak_far_jump_but_keeps_confident_one():
    last = (100, 200.0, 300.0)
    weak_far = _dets([[380, 295, 390, 305]], [0], [0.16])
    chosen, kept = select_ball(weak_far, last, 105, 30.0, 1280)
    assert len(chosen) == 0 and kept == last
    strong_far = _dets([[380, 295, 390, 305]], [0], [0.6])
    chosen, kept = select_ball(strong_far, last, 105, 30.0, 1280)
    assert len(chosen) == 1 and kept[0] == 105
    two = _dets([[205, 300, 215, 310], [900, 100, 910, 110]], [0, 1], [0.2, 0.3])
    chosen, _ = select_ball(two, last, 105, 30.0, 1280)
    assert len(chosen) == 1 and chosen.xyxy[0][0] == pytest.approx(205)
