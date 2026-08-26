"""Decides when a tracked sign becomes a driver alert.

Raw monocular distance estimates are far too noisy to differentiate on
directly -- a few pixels of bounding-box jitter swings the estimate by tens of
centimetres, and naively differencing that produces wild closing speeds. Each
track therefore gets its own constant-velocity Kalman filter over distance; the
filter's velocity state is what time-to-collision is derived from.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from config.settings import (
    CONF_THRESHOLD,
    COOLDOWN_FRAMES,
    CRITICAL_DISTANCE_CM,
    DANGER_DISTANCE_CM,
    DANGER_TTC_SEC,
    DISTANCE_REL_SIGMA,
    FPS,
    MAX_PLAUSIBLE_SPEED_KMH,
    MIN_UPDATES_FOR_TTC,
)
from src.geometry import is_critical
from src.kalman import KalmanFilter, q_discrete_white_noise
from src.logging_config import get_logger

log = get_logger(__name__)

SEVERITY_CRITICAL = "CRITICAL"
SEVERITY_WARNING = "WARNING"


@dataclass
class Alert:
    """A driver alert ready to be published."""

    event_type: str
    confidence: float
    distance: float
    ttc: float | None
    severity: str
    breached: bool
    track_id: int | None = None
    speed_kmh: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class KalmanDistanceFilter:
    """Constant-velocity filter over a single track's distance estimate.

    State is `[distance_cm, velocity_cm_per_frame]`. Velocity is negative when
    the object is approaching.

    Measurement noise is **range-dependent**. Monocular distance comes from
    `d = f*W/p`, so a fixed bounding-box error of a few pixels maps to a
    distance error that grows with d^2: at 40m a single pixel of jitter on a
    30px-wide car moves the estimate by more than a metre. With a constant R
    the filter trusts distant measurements far too much, and differencing them
    produced closing speeds of 250+ km/h on static traffic footage. Scaling the
    measurement variance with range fixes that at the source.
    """

    def __init__(self, rel_sigma: float = DISTANCE_REL_SIGMA,
                 min_sigma_cm: float = 25.0, process_var: float = 1.0) -> None:
        self.kf = KalmanFilter(dim_x=2, dim_z=1)
        self.kf.F = np.array([[1.0, 1.0], [0.0, 1.0]])
        self.kf.H = np.array([[1.0, 0.0]])
        self.kf.P *= 500.0
        self.kf.Q = q_discrete_white_noise(dim=2, dt=1.0, var=process_var)
        self.rel_sigma = rel_sigma
        self.min_sigma_cm = min_sigma_cm
        self.kf.R = np.array([[min_sigma_cm ** 2]])
        self.initialized = False
        self.updates = 0

    @property
    def ready(self) -> bool:
        """Whether the velocity estimate has seen enough data to be trusted."""
        return self.updates >= MIN_UPDATES_FOR_TTC

    def _measurement_variance(self, distance: float) -> float:
        sigma = max(self.min_sigma_cm, self.rel_sigma * abs(distance))
        return sigma ** 2

    def update(self, raw_distance: float) -> tuple[float, float]:
        """Fold in a measurement; return `(smoothed_distance, velocity)`."""
        self.updates += 1

        if not self.initialized:
            # Seed the state from the first measurement rather than predicting
            # away from a zero initial state.
            self.kf.x = np.array([[float(raw_distance)], [0.0]])
            self.initialized = True
            return float(raw_distance), 0.0

        self.kf.R = np.array([[self._measurement_variance(raw_distance)]])
        self.kf.predict()
        self.kf.update(raw_distance)
        return self.kf.x[0].item(), self.kf.x[1].item()


class IntentEngine:
    """Turns a stream of tracked detections into de-duplicated alerts."""

    def __init__(self, fps: float = FPS, cooldown_frames: int = COOLDOWN_FRAMES) -> None:
        self.fps = fps if fps > 0 else 30.0
        self.cooldown_frames = cooldown_frames
        self._filters: dict[Any, KalmanDistanceFilter] = {}
        self._cooldown: dict[Any, int] = {}
        self._speed: dict[Any, float] = {}

    def _closing_speed_kmh(self, velocity_cm_per_frame: float) -> float:
        """Smoothed closing speed in km/h, clamped to a plausible road range.

        Derived from the filter's velocity state rather than by differencing
        raw distance estimates, which is what produced implausible speeds.
        """
        kmh = abs(velocity_cm_per_frame) * self.fps * 0.036
        return round(min(kmh, MAX_PLAUSIBLE_SPEED_KMH), 1)

    def speed_for(self, track_id: int) -> float:
        """Latest smoothed closing speed for a track, for display."""
        return self._speed.get(("track", track_id), 0.0)

    @staticmethod
    def _key(detection: dict[str, Any]) -> Any:
        """Cooldown and filter state are per *track*, falling back to label.

        Keying on the label alone (as an earlier version did) meant a second
        stop sign entering frame inherited the first one's cooldown and
        distance filter, so it would be silently suppressed.
        """
        track_id = detection.get("track_id")
        return ("track", track_id) if track_id is not None else ("label", detection["label"].upper())

    def _get_filter(self, key: Any) -> KalmanDistanceFilter:
        if key not in self._filters:
            self._filters[key] = KalmanDistanceFilter()
        return self._filters[key]

    def _compute_ttc(self, distance: float, velocity: float) -> float | None:
        """Seconds until impact, or `None` if not closing.

        `velocity` is cm/frame and negative when approaching, so closing speed
        in cm/s is `-velocity * fps`.
        """
        if velocity >= -0.5:
            return None
        closing_cm_per_sec = -velocity * self.fps
        if closing_cm_per_sec <= 0:
            return None
        return round(distance / closing_cm_per_sec, 2)

    def evaluate(self, detection: dict[str, Any]) -> Alert | None:
        """Evaluate one tracked detection. Returns an `Alert` or `None`."""
        label = detection["label"].upper()
        conf = float(detection.get("conf", 0.0))
        distance = detection.get("distance")
        key = self._key(detection)

        # Tick the cooldown down even for frames we would otherwise skip,
        # otherwise a suppressed track never becomes eligible again.
        cooling = self._cooldown.get(key, 0)
        if cooling > 0:
            self._cooldown[key] = cooling - 1

        if distance is None or conf < CONF_THRESHOLD:
            return None

        # Always feed the filter so its velocity estimate stays current while
        # the track is in cooldown.
        distance_filter = self._get_filter(key)
        smoothed, velocity = distance_filter.update(float(distance))

        # Withhold TTC until the velocity state has converged, otherwise the
        # first couple of frames produce wild values and fire a spurious
        # CRITICAL alert while the object is still far away.
        ttc = self._compute_ttc(smoothed, velocity) if distance_filter.ready else None

        # Speed comes from the smoothed velocity state, not raw differencing.
        smoothed_speed = (
            self._closing_speed_kmh(velocity) if distance_filter.ready else 0.0
        )
        self._speed[key] = smoothed_speed

        if cooling > 0 or not is_critical(label):
            return None

        # Objects outside the ego corridor are tracked and displayed but do not
        # raise alerts -- a warning about a car three lanes over is noise.
        if detection.get("in_path") is False:
            return None

        dist_breach = smoothed < DANGER_DISTANCE_CM
        ttc_breach = ttc is not None and ttc < DANGER_TTC_SEC
        if not (dist_breach or ttc_breach):
            return None

        self._cooldown[key] = self.cooldown_frames

        critical = smoothed < CRITICAL_DISTANCE_CM or ttc_breach
        severity = SEVERITY_CRITICAL if critical else SEVERITY_WARNING

        proximity_bonus = max(0.0, 1.0 - smoothed / DANGER_DISTANCE_CM) * 20.0
        confidence = round(min(99.0, conf + proximity_bonus), 1)

        alert = Alert(
            event_type=label,
            confidence=confidence,
            distance=round(smoothed, 1),
            ttc=ttc,
            severity=severity,
            breached=critical,
            track_id=detection.get("track_id"),
            speed_kmh=smoothed_speed or float(detection.get("speed_kmh", 0.0)),
        )

        log.info(
            "ALERT %s id=%s dist=%.0fcm ttc=%ss conf=%.1f%% severity=%s",
            label, alert.track_id, smoothed, ttc, confidence, severity,
        )
        return alert

    def forget(self, track_id: int) -> None:
        """Drop state for a track that has left the scene."""
        key = ("track", track_id)
        self._filters.pop(key, None)
        self._cooldown.pop(key, None)
        self._speed.pop(key, None)

    @property
    def tracked_count(self) -> int:
        return len(self._filters)
