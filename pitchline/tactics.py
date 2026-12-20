"""Tactical analytics: team splitting, pitch mapping, physical metrics, possession and pitch control.

Everything here is a pure function of a tracking payload (plus optional calibration), so results can be
recomputed for any completed job without re-running detection.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

import numpy as np

PITCH_LENGTH_M = 105.0
PITCH_WIDTH_M = 68.0
TEAM_LABELS = ("Team A", "Team B")
OTHER_TEAM = -1  # referees, goalkeepers and anything whose shirt matches neither team

# ---------------------------------------------------------------------------
# 1. Team splitting (K-means on shirt colour)
# ---------------------------------------------------------------------------


def estimate_grass_color(frame: np.ndarray) -> np.ndarray | None:
    """Return the median LAB colour of the pitch, sampled from greenish pixels in the lower frame."""
    import cv2

    lower = frame[frame.shape[0] // 3 :: 4, ::4]
    hsv = cv2.cvtColor(lower, cv2.COLOR_BGR2HSV).reshape(-1, 3)
    greenish = (hsv[:, 0] >= 30) & (hsv[:, 0] <= 90) & (hsv[:, 1] >= 40)
    if greenish.sum() < 50:
        return None
    lab = cv2.cvtColor(lower, cv2.COLOR_BGR2LAB).reshape(-1, 3)[greenish]
    return np.median(lab, axis=0).astype(np.float32)


def extract_jersey_color(
    frame: np.ndarray, box: Any, grass_lab: np.ndarray | None = None
) -> list[int] | None:
    """Return the median RGB shirt colour inside a player box, ignoring pitch-coloured pixels.

    Samples the torso (15%-50% of box height, middle half of width) so shorts, socks and the
    background around the player influence the result as little as possible. Only pixels close to
    this frame's grass colour are discarded, so dark-green or other green kits are still measured.
    """
    import cv2

    x1, y1, x2, y2 = (int(round(float(v))) for v in box[:4])
    h, w = y2 - y1, x2 - x1
    if h < 8 or w < 4:
        return None
    fh, fw = frame.shape[:2]
    top = max(0, y1 + int(h * 0.15))
    bottom = min(fh, y1 + int(h * 0.50))
    left = max(0, x1 + int(w * 0.25))
    right = min(fw, x1 + int(w * 0.75))
    crop = frame[top:bottom, left:right]
    if crop.size == 0:
        return None

    if grass_lab is None:
        grass_lab = estimate_grass_color(frame)
    if grass_lab is not None:
        lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB).astype(np.float32)
        grass = np.linalg.norm(lab - grass_lab, axis=2) < 22.0
    else:
        grass = np.zeros(crop.shape[:2], dtype=bool)
    pixels = crop[~grass]
    if len(pixels) < max(4, crop.shape[0] * crop.shape[1] // 10):
        pixels = crop.reshape(-1, 3)
    b, g, r = np.median(pixels.reshape(-1, 3), axis=0)
    return [int(r), int(g), int(b)]


def _rgb_to_lab(colors: np.ndarray) -> np.ndarray:
    import cv2

    bgr = colors[:, ::-1].astype(np.uint8).reshape(-1, 1, 3)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32)


def _kmeans2(points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Deterministic 2-means (farthest-point init) returning labels and centroids."""
    first = points[np.argmax(np.linalg.norm(points - points.mean(axis=0), axis=1))]
    second = points[np.argmax(np.linalg.norm(points - first, axis=1))]
    centroids = np.stack([first, second]).astype(np.float64)
    labels = np.zeros(len(points), dtype=int)
    for iteration in range(50):
        dists = np.linalg.norm(points[:, None, :] - centroids[None, :, :], axis=2)
        new_labels = dists.argmin(axis=1)
        if iteration > 0 and np.array_equal(new_labels, labels):
            break
        labels = new_labels
        for k in range(2):
            if np.any(labels == k):
                centroids[k] = points[labels == k].mean(axis=0)
    return labels, centroids


def assign_teams(tracking: dict[str, Any], *, min_samples: int = 2) -> dict[str, Any]:
    """Cluster player tracks into two teams by shirt colour.

    Returns ``{"available": bool, "track_teams": {track_id: 0|1|-1}, "teams": [...], "reason": str|None}``.
    Tracks whose colour sits far from both team centroids are labelled ``-1`` (referee / other).
    """
    per_track: dict[int, list[list[int]]] = defaultdict(list)
    for record in tracking.get("records") or []:
        for player in record.get("players") or []:
            color = player.get("color")
            if color and len(color) == 3:
                per_track[int(player["track_id"])].append(color)

    track_ids = [tid for tid, cols in per_track.items() if len(cols) >= min_samples]
    if len(track_ids) < 2:
        return {
            "available": False,
            "track_teams": {},
            "teams": [],
            "reason": "Not enough shirt-colour samples. Re-run the analysis to collect them.",
        }

    track_rgb = np.array([np.median(np.array(per_track[t]), axis=0) for t in track_ids], dtype=np.float64)
    lab = _rgb_to_lab(track_rgb).astype(np.float64)
    labels, centroids = _kmeans2(lab)

    # Stable ordering: the lighter shirt colour is always Team A.
    if centroids[0][0] < centroids[1][0]:
        labels = 1 - labels
        centroids = centroids[::-1].copy()

    dists = np.linalg.norm(lab - centroids[labels], axis=1)
    separation = float(np.linalg.norm(centroids[0] - centroids[1]))
    # A track is "other" when it is closer to neither team than half the gap between the teams.
    outlier_cut = max(18.0, 0.5 * separation)
    track_teams: dict[int, int] = {}
    for tid, label, dist in zip(track_ids, labels, dists):
        track_teams[int(tid)] = int(label) if dist <= outlier_cut else OTHER_TEAM

    teams = []
    for k in range(2):
        members = [t for t, team in track_teams.items() if team == k]
        rgb = track_rgb[[i for i, t in enumerate(track_ids) if track_teams[int(t)] == k]]
        color = [int(v) for v in np.median(rgb, axis=0)] if len(rgb) else [128, 128, 128]
        teams.append({"team": k, "label": TEAM_LABELS[k], "color": color, "track_count": len(members)})

    return {
        "available": True,
        "track_teams": track_teams,
        "teams": teams,
        "other_track_count": sum(1 for team in track_teams.values() if team == OTHER_TEAM),
        "color_separation": round(separation, 1),
        "reason": None,
    }


# ---------------------------------------------------------------------------
# 2. Field mapping: camera-motion compensation + pixel -> pitch metres
# ---------------------------------------------------------------------------

IDENTITY_AFFINE = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]
PLAYER_HEIGHT_M = 1.8
ASSUMED_HORIZONTAL_FOV_DEG = 35.0  # typical wide broadcast shot; only used without calibration


def _compose(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Return the 2x3 affine equal to applying ``b`` first, then ``a``."""
    a3 = np.vstack([a, [0.0, 0.0, 1.0]])
    b3 = np.vstack([b, [0.0, 0.0, 1.0]])
    return (a3 @ b3)[:2]


class CameraMotionEstimator:
    """Track broadcast camera pan/zoom between sampled frames with sparse optical flow.

    ``update`` returns the cumulative affine mapping the current frame into the coordinates of
    the first frame of the current *segment*. A hard cut (too few consistent background points)
    starts a new segment, because positions across a cut cannot be compared.
    """

    def __init__(self, *, min_inliers: int = 25) -> None:
        self.min_inliers = min_inliers
        self._prev_gray: np.ndarray | None = None
        self._cumulative = np.array(IDENTITY_AFFINE, dtype=np.float64)
        self.segment = 0

    def _mask(self, gray: np.ndarray, boxes: Any) -> np.ndarray:
        h, w = gray.shape
        mask = np.zeros_like(gray, dtype=np.uint8)
        # Skip the top band (scoreboard, stands, ad boards) and bottom edge (channel logos).
        mask[int(h * 0.15) : int(h * 0.88), :] = 255
        for box in boxes:
            x1, y1, x2, y2 = (int(v) for v in box[:4])
            mask[max(0, y1 - 5) : y2 + 5, max(0, x1 - 5) : x2 + 5] = 0
        return mask

    def update(self, frame: np.ndarray, player_boxes: Any) -> tuple[list[list[float]], int]:
        import cv2

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        if self._prev_gray is None or self._prev_gray.shape != gray.shape:
            self._prev_gray = gray
            return self._cumulative.round(6).tolist(), self.segment

        prev_pts = cv2.goodFeaturesToTrack(
            self._prev_gray,
            maxCorners=300,
            qualityLevel=0.01,
            minDistance=8,
            mask=self._mask(self._prev_gray, player_boxes),
        )
        step = None
        if prev_pts is not None and len(prev_pts) >= self.min_inliers:
            next_pts, status, _ = cv2.calcOpticalFlowPyrLK(self._prev_gray, gray, prev_pts, None)
            ok = status.reshape(-1) == 1
            if ok.sum() >= self.min_inliers:
                # Maps current-frame points back onto the previous frame.
                step, inliers = cv2.estimateAffinePartial2D(
                    next_pts[ok], prev_pts[ok], method=cv2.RANSAC, ransacReprojThreshold=2.0
                )
                if step is None or inliers is None or int(inliers.sum()) < self.min_inliers:
                    step = None

        if step is None:
            self.segment += 1
            self._cumulative = np.array(IDENTITY_AFFINE, dtype=np.float64)
        else:
            self._cumulative = _compose(self._cumulative, step)
        self._prev_gray = gray
        return self._cumulative.round(6).tolist(), self.segment


def foot_point(item: dict[str, Any]) -> tuple[float, float]:
    """Bottom-centre of a bounding box: where the player touches the ground."""
    return float(item["x"]) + float(item["width"]) / 2.0, float(item["y"]) + float(item["height"])


def _apply_affine(m: Any, x: float, y: float) -> tuple[float, float]:
    return (m[0][0] * x + m[0][1] * y + m[0][2], m[1][0] * x + m[1][1] * y + m[1][2])


def _affine_scale(m: Any) -> float:
    return math.hypot(m[0][0], m[1][0]) or 1.0


def to_reference(record: dict[str, Any], x: float, y: float) -> tuple[float, float]:
    """Map an image point of ``record`` into its camera segment's reference-frame pixels."""
    m = record.get("camera") or IDENTITY_AFFINE
    return _apply_affine(m, x, y)


def validate_calibration(points: Any) -> list[dict[str, list[float]]]:
    """Validate ``[{"pixel": [x, y], "pitch": [x_m, y_m]}, ...]`` with at least 4 points."""
    if not isinstance(points, list) or len(points) < 4:
        raise ValueError("Pitch calibration needs at least 4 points of the form {'pixel': [x, y], 'pitch': [x, y]}.")
    cleaned = []
    for point in points:
        try:
            px = [float(point["pixel"][0]), float(point["pixel"][1])]
            pm = [float(point["pitch"][0]), float(point["pitch"][1])]
        except (KeyError, TypeError, IndexError, ValueError) as exc:
            raise ValueError(f"Invalid calibration point {point!r}: {exc}") from exc
        if not all(math.isfinite(v) for v in px + pm):
            raise ValueError(f"Calibration point {point!r} contains a non-finite value.")
        cleaned.append({"pixel": px, "pitch": pm})
    return cleaned


class PitchTransform:
    """Map reference-frame pixels to pitch metres.

    * ``homography`` mode uses user-supplied pixel<->pitch correspondences (true bird's-eye view).
    * ``approximate`` mode uses a pinhole model whose scale comes from player heights; positions are
      camera-relative and placed around the pitch centre for display.
    """

    def __init__(self, tracking: dict[str, Any], calibration: Any = None) -> None:
        import cv2

        source = tracking.get("source_video") or {}
        self.width = float(source.get("width") or tracking.get("width") or 1280)
        self.height = float(source.get("height") or tracking.get("height") or 720)
        self.mode = "unavailable"
        self.reason: str | None = None
        self._h: np.ndarray | None = None
        self._height_fit: tuple[float, float] | None = None
        self._focal = self.width / (2.0 * math.tan(math.radians(ASSUMED_HORIZONTAL_FOV_DEG) / 2.0))
        self._depth_centre = 0.0

        if calibration:
            points = validate_calibration(calibration)
            src = np.array([p["pixel"] for p in points], dtype=np.float32)
            dst = np.array([p["pitch"] for p in points], dtype=np.float32)
            h, _ = cv2.findHomography(src, dst, 0)
            if h is None:
                raise ValueError("Calibration points are degenerate (e.g. collinear); pick 4+ spread-out pitch markings.")
            self._h = h
            self.mode = "homography"
            return

        # Fit bbox height (in reference pixels) as a linear function of foot y.
        ys, hs = [], []
        for record in tracking.get("records") or []:
            scale = _affine_scale(record.get("camera") or IDENTITY_AFFINE)
            for player in record.get("players") or []:
                fx, fy = to_reference(record, *foot_point(player))
                ys.append(fy)
                hs.append(float(player["height"]) * scale)
        if len(ys) < 10:
            self.reason = "Too few player detections to estimate the pitch scale."
            return
        ys_arr, hs_arr = np.array(ys), np.array(hs)
        if np.ptp(ys_arr) < 1.0:
            slope, intercept = 0.0, float(np.median(hs_arr))
        else:
            slope, intercept = np.polyfit(ys_arr, hs_arr, 1)
        if slope <= 0:
            # No usable perspective cue (e.g. very flat or very zoomed shot): constant scale.
            slope, intercept = 0.0, float(np.median(hs_arr))
        self._height_fit = (float(slope), float(intercept))
        depths = [self._depth(y) for y in ys_arr]
        self._depth_centre = float(np.median(depths))
        self.mode = "approximate"

    def _expected_height(self, y: float) -> float:
        slope, intercept = self._height_fit  # type: ignore[misc]
        return max(4.0, slope * y + intercept)

    def _depth(self, y: float) -> float:
        return self._focal * PLAYER_HEIGHT_M / self._expected_height(y)

    def to_pitch(self, x: float, y: float) -> tuple[float, float] | None:
        """Reference-frame pixel -> (x_m along the pitch length, y_m across the pitch width)."""
        if self.mode == "homography":
            px = np.array([[[x, y]]], dtype=np.float64)
            import cv2

            mx, my = cv2.perspectiveTransform(px, self._h)[0][0]
            return float(mx), float(my)
        if self.mode == "approximate":
            metres_per_px = PLAYER_HEIGHT_M / self._expected_height(y)
            lateral = (x - self.width / 2.0) * metres_per_px
            depth = self._depth(y) - self._depth_centre
            # Far side of the image -> top of the radar (small y).
            return PITCH_LENGTH_M / 2.0 + lateral, PITCH_WIDTH_M / 2.0 - depth
        return None

    def describe(self) -> dict[str, Any]:
        notes = {
            "homography": "Calibrated homography: positions are in real pitch metres.",
            "approximate": (
                "Approximate: no calibration points were given, so the scale comes from player heights "
                f"(~{PLAYER_HEIGHT_M} m) and an assumed {ASSUMED_HORIZONTAL_FOV_DEG:.0f} degree lens. "
                "Positions are camera-relative and centred on the pitch for display."
            ),
            "unavailable": self.reason or "Pitch mapping unavailable.",
        }
        return {"mode": self.mode, "note": notes[self.mode], "pitch": [PITCH_LENGTH_M, PITCH_WIDTH_M]}


def record_positions(
    record: dict[str, Any], transform: PitchTransform, track_teams: dict[int, int] | None = None
) -> dict[str, Any]:
    """Pitch-metre positions of every player (and the ball) in one tracking record."""
    teams = track_teams or {}
    players = []
    for player in record.get("players") or []:
        pos = transform.to_pitch(*to_reference(record, *foot_point(player)))
        if pos is None:
            continue
        tid = int(player["track_id"])
        players.append({"track_id": tid, "team": teams.get(tid), "x": round(pos[0], 2), "y": round(pos[1], 2)})
    ball = None
    for item in record.get("ball") or []:
        # Treat the ball as on the ground: use the bottom of its box.
        pos = transform.to_pitch(*to_reference(record, *foot_point(item)))
        if pos is not None:
            ball = {"x": round(pos[0], 2), "y": round(pos[1], 2)}
            break
    return {
        "frame": int(record.get("frame", 0)),
        "timestamp_seconds": float(record.get("timestamp_seconds", 0.0)),
        "segment": int(record.get("camera_segment", 0)),
        "players": players,
        "ball": ball,
    }


# ---------------------------------------------------------------------------
# 3. Physical metrics: distance and speed in metres
# ---------------------------------------------------------------------------

MAX_HUMAN_SPEED_MPS = 12.0  # faster steps are tracking errors (ID switches, box jumps)
SMOOTHING_WINDOW_S = 0.6
TOP_SPEED_WINDOW_S = 1.0
MAX_GAP_S = 1.5


def _smooth(points: list[tuple[float, float, float]]) -> list[tuple[float, float, float]]:
    """Centred moving average over ~SMOOTHING_WINDOW_S of (t, x, y) samples.

    The window shrinks symmetrically near the ends of a run, so endpoints are not pulled inward
    (which would under-report distance and speed).
    """
    if not points:
        return []
    t_first, t_last = points[0][0], points[-1][0]
    out = []
    for t, _, _ in points:
        half = min(SMOOTHING_WINDOW_S / 2.0, t - t_first, t_last - t) + 1e-9
        window = [(x, y) for tt, x, y in points if abs(tt - t) <= half]
        out.append((t, sum(p[0] for p in window) / len(window), sum(p[1] for p in window) / len(window)))
    return out


def _runs(samples: list[tuple[float, int, float, float]]) -> list[list[tuple[float, float, float]]]:
    """Split (t, segment, x, y) samples into contiguous runs (same camera segment, no long gaps)."""
    runs: list[list[tuple[float, float, float]]] = []
    current: list[tuple[float, float, float]] = []
    prev: tuple[float, int] | None = None
    for t, seg, x, y in samples:
        if prev is not None and (seg != prev[1] or t - prev[0] > MAX_GAP_S):
            runs.append(current)
            current = []
        current.append((t, x, y))
        prev = (t, seg)
    if current:
        runs.append(current)
    return runs


def compute_physical_metrics(positions: list[dict[str, Any]]) -> dict[int, dict[str, float]]:
    """Per-track distance covered (m), top speed and average speed (km/h) from pitch positions."""
    samples: dict[int, list[tuple[float, int, float, float]]] = defaultdict(list)
    for frame in positions:
        for p in frame["players"]:
            samples[p["track_id"]].append((frame["timestamp_seconds"], frame["segment"], p["x"], p["y"]))

    result: dict[int, dict[str, float]] = {}
    for tid, track in samples.items():
        track.sort()
        distance = 0.0
        moving_time = 0.0
        top_speed = 0.0
        for run in _runs(track):
            smooth = _smooth(run)
            for (t0, x0, y0), (t1, x1, y1) in zip(smooth, smooth[1:]):
                dt = t1 - t0
                if dt <= 0:
                    continue
                step = math.hypot(x1 - x0, y1 - y0)
                if step / dt > MAX_HUMAN_SPEED_MPS:
                    continue
                distance += step
                moving_time += dt
            j = 0
            for i, (t0, x0, y0) in enumerate(smooth):
                j = max(j, i + 1)
                while j < len(smooth) and smooth[j][0] - t0 < TOP_SPEED_WINDOW_S:
                    j += 1
                if j >= len(smooth):
                    break
                t1, x1, y1 = smooth[j]
                speed = math.hypot(x1 - x0, y1 - y0) / (t1 - t0)
                if speed <= MAX_HUMAN_SPEED_MPS:
                    top_speed = max(top_speed, speed)
        result[tid] = {
            "distance_m": round(distance, 1),
            "tracked_seconds": round(moving_time, 1),
            "top_speed_kmh": round(top_speed * 3.6, 1),
            "avg_speed_kmh": round((distance / moving_time) * 3.6, 1) if moving_time > 0 else 0.0,
        }
    return result


# ---------------------------------------------------------------------------
# 4. Ball possession: team of the nearest player to the ball
# ---------------------------------------------------------------------------


def compute_possession(tracking: dict[str, Any], track_teams: dict[int, int]) -> dict[str, Any]:
    """Credit each sampled frame to the team of the player closest to the ball.

    Distance is measured in image pixels between the ball and the player's feet, with a threshold of
    roughly one body height, so it is unaffected by pitch-mapping errors. When nobody is close (passes,
    loose balls) the last team in possession keeps it; frames before anyone controls the ball are skipped.
    """
    counts = [0, 0]
    timeline: list[dict[str, Any]] = []
    last_team: int | None = None
    controlled_samples = 0
    for record in tracking.get("records") or []:
        balls = record.get("ball") or []
        team_now: int | None = None
        if balls:
            ball = balls[0]
            bx = float(ball["x"]) + float(ball["width"]) / 2.0
            by = float(ball["y"]) + float(ball["height"]) / 2.0
            best: tuple[float, int] | None = None
            for player in record.get("players") or []:
                team = track_teams.get(int(player["track_id"]))
                if team not in (0, 1):
                    continue
                fx, fy = foot_point(player)
                dist = math.hypot(bx - fx, by - fy)
                if dist <= float(player["height"]) * 1.0 and (best is None or dist < best[0]):
                    best = (dist, team)
            if best is not None:
                team_now = best[1]
                controlled_samples += 1
        if team_now is not None:
            last_team = team_now
        if last_team is not None:
            counts[last_team] += 1
        timeline.append(
            {
                "timestamp_seconds": float(record.get("timestamp_seconds", 0.0)),
                "team": last_team,
                "controlled": team_now is not None,
            }
        )
    total = sum(counts)
    return {
        "available": total > 0,
        "percent": [round(100.0 * c / total, 1) for c in counts] if total else [0.0, 0.0],
        "samples": counts,
        "controlled_samples": controlled_samples,
        "timeline": timeline,
        "reason": None if total else "The ball was never close enough to a team player to assign possession.",
    }


# ---------------------------------------------------------------------------
# 6. Pitch control (Voronoi) and team heatmaps
# ---------------------------------------------------------------------------

CONTROL_CELL_M = 3.0
HEATMAP_CELL_M = 5.0


def _grid(cell: float) -> tuple[np.ndarray, np.ndarray, int, int]:
    nx, ny = int(math.ceil(PITCH_LENGTH_M / cell)), int(math.ceil(PITCH_WIDTH_M / cell))
    xs = (np.arange(nx) + 0.5) * PITCH_LENGTH_M / nx
    ys = (np.arange(ny) + 0.5) * PITCH_WIDTH_M / ny
    gx, gy = np.meshgrid(xs, ys)
    return gx, gy, nx, ny


def pitch_control_grid(players: list[dict[str, Any]], cell: float = CONTROL_CELL_M) -> np.ndarray | None:
    """Voronoi pitch control: each cell takes the team of its nearest player (rows=y, cols=x)."""
    pts = [(p["x"], p["y"], p["team"]) for p in players if p.get("team") in (0, 1)]
    if not any(t == 0 for *_, t in pts) or not any(t == 1 for *_, t in pts):
        return None
    gx, gy, _, _ = _grid(cell)
    arr = np.array(pts, dtype=np.float64)
    d = (gx[..., None] - arr[:, 0]) ** 2 + (gy[..., None] - arr[:, 1]) ** 2
    return arr[:, 2][d.argmin(axis=2)].astype(np.int8)


def compute_pitch_control(positions: list[dict[str, Any]]) -> dict[str, Any]:
    """Average share of the pitch each team controls, plus a per-cell Team A control frequency map."""
    total = None
    frames = 0
    for frame in positions:
        grid = pitch_control_grid(frame["players"])
        if grid is None:
            continue
        team_a = (grid == 0).astype(np.float64)
        total = team_a if total is None else total + team_a
        frames += 1
    _, _, nx, ny = _grid(CONTROL_CELL_M)
    if not frames:
        return {"available": False, "percent": [0.0, 0.0], "frames": 0, "cols": nx, "rows": ny, "team_a_share": [],
                "reason": "No frame had players from both teams."}
    share = total / frames
    team_a_pct = round(float(share.mean()) * 100.0, 1)
    return {
        "available": True,
        "percent": [team_a_pct, round(100.0 - team_a_pct, 1)],
        "frames": frames,
        "cols": nx,
        "rows": ny,
        "cell_m": CONTROL_CELL_M,
        "team_a_share": [[round(float(v), 3) for v in row] for row in share],
        "reason": None,
    }


def compute_team_heatmaps(positions: list[dict[str, Any]]) -> dict[str, Any]:
    """Count team positions on a pitch grid (rows=y, cols=x) for each team."""
    _, _, nx, ny = _grid(HEATMAP_CELL_M)
    grids = [np.zeros((ny, nx), dtype=np.int64), np.zeros((ny, nx), dtype=np.int64)]
    for frame in positions:
        for p in frame["players"]:
            team = p.get("team")
            if team not in (0, 1):
                continue
            if not (0 <= p["x"] <= PITCH_LENGTH_M and 0 <= p["y"] <= PITCH_WIDTH_M):
                continue
            cx = min(nx - 1, int(p["x"] / PITCH_LENGTH_M * nx))
            cy = min(ny - 1, int(p["y"] / PITCH_WIDTH_M * ny))
            grids[team][cy, cx] += 1
    return {
        "cols": nx,
        "rows": ny,
        "cell_m": HEATMAP_CELL_M,
        "teams": [g.tolist() for g in grids],
        "max_count": int(max(g.max() for g in grids)),
    }


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


def compute_tactical_analysis(tracking: dict[str, Any], calibration: Any = None) -> dict[str, Any]:
    """Run every tactical step and return one JSON-serialisable result.

    ``calibration`` defaults to ``processing_config.pitch_calibration`` stored in the tracking payload.
    """
    if calibration is None:
        calibration = (tracking.get("processing_config") or {}).get("pitch_calibration")
    records = tracking.get("records") or []

    teams = assign_teams(tracking)
    track_teams: dict[int, int] = teams["track_teams"]

    warnings: list[str] = []
    try:
        transform = PitchTransform(tracking, calibration)
    except ValueError as exc:
        warnings.append(f"Pitch calibration ignored: {exc}")
        transform = PitchTransform(tracking, None)
    camera_compensated = any("camera" in r for r in records)
    if records and not camera_compensated:
        warnings.append(
            "This analysis predates camera-motion compensation, so camera pans count as player movement. "
            "Re-run it for accurate speed and distance."
        )
    if not teams["available"]:
        warnings.append(teams["reason"])

    positions = [record_positions(r, transform, track_teams) for r in records] if transform.mode != "unavailable" else []
    physical = compute_physical_metrics(positions)
    players = []
    for tid, stats in physical.items():
        players.append({"track_id": tid, "team": track_teams.get(tid), **stats})
    players.sort(key=lambda p: p["distance_m"], reverse=True)

    team_totals = []
    for k in range(2):
        members = [p for p in players if p["team"] == k]
        team_totals.append(
            {
                "team": k,
                "distance_m": round(sum(p["distance_m"] for p in members), 1),
                "top_speed_kmh": max((p["top_speed_kmh"] for p in members), default=0.0),
                "players": len(members),
            }
        )

    possession = compute_possession(tracking, track_teams) if teams["available"] else {
        "available": False, "percent": [0.0, 0.0], "samples": [0, 0], "controlled_samples": 0, "timeline": [],
        "reason": "Teams are needed to assign possession.",
    }
    control = compute_pitch_control(positions) if teams["available"] else {
        "available": False, "percent": [0.0, 0.0], "frames": 0, "team_a_share": [], "reason": "Teams are needed for pitch control.",
    }

    return {
        "teams": {k: v for k, v in teams.items() if k != "track_teams"},
        "track_teams": {str(k): v for k, v in track_teams.items()},
        "mapping": {**transform.describe(), "camera_compensated": camera_compensated,
                    "camera_segments": len({int(r.get("camera_segment", 0)) for r in records})},
        "physical": {"players": players, "teams": team_totals},
        "possession": possession,
        "pitch_control": control,
        "heatmaps": compute_team_heatmaps(positions),
        "positions": positions,
        "warnings": warnings,
    }


def summarize_tactical(analysis: dict[str, Any]) -> dict[str, Any]:
    """Compact summary (no per-frame data) suitable for metrics.json and reports."""
    possession = {k: v for k, v in analysis["possession"].items() if k != "timeline"}
    control = {k: v for k, v in analysis["pitch_control"].items() if k != "team_a_share"}
    return {
        "teams": analysis["teams"],
        "mapping": analysis["mapping"],
        "physical": analysis["physical"],
        "possession": possession,
        "pitch_control": control,
        "warnings": analysis["warnings"],
    }
