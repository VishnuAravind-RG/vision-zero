"""SORT — Simple Online and Realtime Tracking.

A Kalman filter per object in bounding-box space, associated frame to frame by
IoU using the Hungarian algorithm. This gives each detected sign a stable ID as
the vehicle approaches it, which is what lets the intent engine reason about a
single object's closing speed instead of a stream of unrelated detections.

Reference: Bewley et al., "Simple Online and Realtime Tracking" (ICIP 2016).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from src.kalman import KalmanFilter

try:
    from scipy.optimize import linear_sum_assignment

    _HAS_SCIPY = True
except ImportError:  # pragma: no cover - exercised only without scipy
    _HAS_SCIPY = False


Detection = dict[str, Any]


def iou(bb_test: Sequence[float], bb_gt: Sequence[float]) -> float:
    """Intersection-over-union of two `[x1, y1, x2, y2]` boxes."""
    xx1 = max(bb_test[0], bb_gt[0])
    yy1 = max(bb_test[1], bb_gt[1])
    xx2 = min(bb_test[2], bb_gt[2])
    yy2 = min(bb_test[3], bb_gt[3])

    w = max(0.0, xx2 - xx1)
    h = max(0.0, yy2 - yy1)
    intersection = w * h

    area_test = max(0.0, bb_test[2] - bb_test[0]) * max(0.0, bb_test[3] - bb_test[1])
    area_gt = max(0.0, bb_gt[2] - bb_gt[0]) * max(0.0, bb_gt[3] - bb_gt[1])
    union = area_test + area_gt - intersection

    return float(intersection / union) if union > 0 else 0.0


def _greedy_assignment(cost: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Fallback matcher used when scipy is unavailable.

    Repeatedly takes the globally best remaining pair. Not optimal like the
    Hungarian algorithm, but adequate for the handful of objects in frame here.
    """
    cost = cost.copy()
    rows: list[int] = []
    cols: list[int] = []

    while cost.size and np.isfinite(cost).any():
        r, c = np.unravel_index(np.argmin(cost), cost.shape)
        if not np.isfinite(cost[r, c]):
            break
        rows.append(int(r))
        cols.append(int(c))
        cost[r, :] = np.inf
        cost[:, c] = np.inf

    return np.array(rows, dtype=int), np.array(cols, dtype=int)


def associate_detections(
    detections: np.ndarray,
    trackers: np.ndarray,
    iou_threshold: float = 0.3,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Match detections to existing tracks by IoU.

    Returns `(matches, unmatched_detections, unmatched_trackers)` where
    `matches` is an (N, 2) array of `[detection_index, tracker_index]`.
    """
    n_det = len(detections)
    n_trk = len(trackers)

    if n_trk == 0 or n_det == 0:
        return (
            np.empty((0, 2), dtype=int),
            np.arange(n_det, dtype=int),
            np.arange(n_trk, dtype=int),
        )

    iou_matrix = np.zeros((n_det, n_trk), dtype=float)
    for d, det in enumerate(detections):
        for t, trk in enumerate(trackers):
            iou_matrix[d, t] = iou(det, trk)

    if _HAS_SCIPY:
        row_ind, col_ind = linear_sum_assignment(-iou_matrix)
    else:
        row_ind, col_ind = _greedy_assignment(-iou_matrix)

    matches: list[list[int]] = []
    matched_dets: set[int] = set()
    matched_trks: set[int] = set()

    for d, t in zip(row_ind, col_ind, strict=False):
        if iou_matrix[d, t] < iou_threshold:
            continue
        matches.append([int(d), int(t)])
        matched_dets.add(int(d))
        matched_trks.add(int(t))

    unmatched_dets = np.array(
        [d for d in range(n_det) if d not in matched_dets], dtype=int
    )
    unmatched_trks = np.array(
        [t for t in range(n_trk) if t not in matched_trks], dtype=int
    )
    matched = np.array(matches, dtype=int) if matches else np.empty((0, 2), dtype=int)

    return matched, unmatched_dets, unmatched_trks


class KalmanBoxTracker:
    """Tracks one object as a constant-velocity box in `[x, y, area, ratio]` space."""

    count = 0

    def __init__(self, bbox: Sequence[float], label: str, distance: float | None,
                 fps: float = 30.0) -> None:
        self.kf = KalmanFilter(dim_x=7, dim_z=4)

        # State: [x, y, area, ratio, vx, vy, v_area]
        self.kf.F = np.array([
            [1, 0, 0, 0, 1, 0, 0],
            [0, 1, 0, 0, 0, 1, 0],
            [0, 0, 1, 0, 0, 0, 1],
            [0, 0, 0, 1, 0, 0, 0],
            [0, 0, 0, 0, 1, 0, 0],
            [0, 0, 0, 0, 0, 1, 0],
            [0, 0, 0, 0, 0, 0, 1],
        ], dtype=float)

        self.kf.H = np.array([
            [1, 0, 0, 0, 0, 0, 0],
            [0, 1, 0, 0, 0, 0, 0],
            [0, 0, 1, 0, 0, 0, 0],
            [0, 0, 0, 1, 0, 0, 0],
        ], dtype=float)

        # Area and aspect ratio are noisier measurements than centroid position.
        self.kf.R[2:, 2:] *= 10.0
        # Velocities are unobservable at birth, so start them highly uncertain.
        self.kf.P[4:, 4:] *= 1000.0
        self.kf.P *= 10.0
        self.kf.Q[-1, -1] *= 0.01
        self.kf.Q[4:, 4:] *= 0.01

        self.kf.x[:4] = self._bbox_to_z(bbox)

        self.id = KalmanBoxTracker.count
        KalmanBoxTracker.count += 1

        # A newly created track counts as one hit; it was born from a detection.
        self.hits = 1
        self.hit_streak = 1
        self.age = 0
        self.time_since_update = 0

        self.label = label
        self.distance = distance
        self.fps = fps
        self.dist_history: list[float] = [distance] if distance is not None else []
        self.speed_kmh = 0.0
        self.closing = False

    @staticmethod
    def _bbox_to_z(bbox: Sequence[float]) -> np.ndarray:
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        x = bbox[0] + w / 2.0
        y = bbox[1] + h / 2.0
        s = w * h
        r = w / float(h) if h > 0 else 1.0
        return np.array([[x], [y], [s], [r]], dtype=float)

    @staticmethod
    def _x_to_bbox(x: np.ndarray) -> np.ndarray:
        area = abs(x[2].item())
        ratio = abs(x[3].item()) or 1.0
        w = np.sqrt(area * ratio)
        h = area / w if w > 0 else 0.0
        cx, cy = x[0].item(), x[1].item()
        return np.array([cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0])

    def _update_speed(self, distance: float) -> None:
        """Estimate closing speed from the recent distance history."""
        self.dist_history.append(distance)
        if len(self.dist_history) > 10:
            self.dist_history.pop(0)

        if len(self.dist_history) < 3:
            return

        diffs = np.diff(self.dist_history)
        # Signed: negative means the object is getting closer.
        mean_cm_per_frame = float(np.mean(diffs))
        self.closing = mean_cm_per_frame < 0
        cm_per_sec = abs(mean_cm_per_frame) * self.fps
        self.speed_kmh = round(cm_per_sec * 0.036, 1)

    def update(self, bbox: Sequence[float], label: str, distance: float | None) -> None:
        self.time_since_update = 0
        self.hits += 1
        self.hit_streak += 1
        self.label = label
        self.distance = distance

        if distance is not None:
            self._update_speed(distance)

        self.kf.update(self._bbox_to_z(bbox))

    def predict(self) -> np.ndarray:
        # Guard against the predicted area going negative, which would make the
        # box width imaginary.
        if self.kf.x[6].item() + self.kf.x[2].item() <= 0:
            self.kf.x[6] = 0.0

        self.kf.predict()
        self.age += 1

        if self.time_since_update > 0:
            self.hit_streak = 0
        self.time_since_update += 1

        return self.get_state()

    def get_state(self) -> np.ndarray:
        return self._x_to_bbox(self.kf.x)


class SORTTracker:
    """Multi-object tracker producing stable IDs across frames."""

    def __init__(self, max_age: int = 5, min_hits: int = 2,
                 iou_threshold: float = 0.3, fps: float = 30.0) -> None:
        self.max_age = max_age
        self.min_hits = min_hits
        self.iou_threshold = iou_threshold
        self.fps = fps
        self.trackers: list[KalmanBoxTracker] = []
        self.frame_count = 0

    def update(self, detections: list[Detection] | None = None) -> list[dict[str, Any]]:
        """Advance all tracks one frame and fold in this frame's detections."""
        detections = detections or []
        self.frame_count += 1

        # Predict, dropping any track whose filter has diverged. Building the
        # survivor list and the prediction array together keeps tracker indices
        # aligned with rows of `trks` -- an earlier version compressed the array
        # after the fact, which silently shifted indices and applied detections
        # to the wrong track.
        survivors: list[KalmanBoxTracker] = []
        predicted: list[np.ndarray] = []
        for trk in self.trackers:
            pos = trk.predict()
            if np.any(np.isnan(pos)) or np.any(np.isinf(pos)):
                continue
            survivors.append(trk)
            predicted.append(pos[:4])

        self.trackers = survivors
        trks = np.array(predicted, dtype=float) if predicted else np.empty((0, 4))

        det_boxes = (
            np.array([[d["x1"], d["y1"], d["x2"], d["y2"]] for d in detections], dtype=float)
            if detections
            else np.empty((0, 4))
        )

        matched, unmatched_dets, _ = associate_detections(
            det_boxes, trks, self.iou_threshold
        )

        for det_idx, trk_idx in matched:
            d = detections[det_idx]
            self.trackers[trk_idx].update(
                [d["x1"], d["y1"], d["x2"], d["y2"]], d["label"], d.get("distance")
            )

        for det_idx in unmatched_dets:
            d = detections[det_idx]
            self.trackers.append(KalmanBoxTracker(
                [d["x1"], d["y1"], d["x2"], d["y2"]],
                d["label"],
                d.get("distance"),
                fps=self.fps,
            ))

        # Retire stale tracks before reporting.
        self.trackers = [t for t in self.trackers if t.time_since_update <= self.max_age]

        results: list[dict[str, Any]] = []
        for trk in self.trackers:
            confirmed = trk.hits >= self.min_hits or self.frame_count <= self.min_hits
            if not confirmed:
                continue
            results.append({
                "id": trk.id,
                "label": trk.label,
                "distance": trk.distance,
                "speed_kmh": trk.speed_kmh,
                "closing": trk.closing,
                "bbox": trk.get_state().tolist(),
                "hits": trk.hits,
                # True when the track is being carried by prediction alone
                # because the detector missed it this frame.
                "coasting": trk.time_since_update > 0,
            })

        return results

    @staticmethod
    def reset_ids() -> None:
        """Reset the global track-ID counter (used by tests)."""
        KalmanBoxTracker.count = 0
