"""Central configuration for VISION-ZERO, loaded from the environment / `.env`.

Every tunable in the pipeline is resolved here so that the detection,
tracking and alerting stages never read `os.environ` directly. See
`.env.example` for a documented template.
"""

from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

CameraSource = int | str


def _env_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, default))
    except (TypeError, ValueError):
        return default


def _env_float(key: str, default: float) -> float:
    try:
        return float(os.getenv(key, default))
    except (TypeError, ValueError):
        return default


def _env_bool(key: str, default: bool) -> bool:
    raw = os.getenv(key)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_camera_source(key: str, default: str) -> CameraSource:
    """Camera source may be a device index (`0`) or a path / RTSP URL."""
    raw = os.getenv(key, default)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return raw


# --- Kafka -----------------------------------------------------------------

KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")

# Primary alert topic. Demo scripts publish here and the dashboard listens here.
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "vision_zero_alerts")

# Routing topics. Alerts that breach a danger threshold are routed to the fleet
# topic, everything else to the maps topic.
FLEET_TOPIC = os.getenv("FLEET_TOPIC", "fleet_hr_topic")
MAPS_TOPIC = os.getenv("MAPS_TOPIC", "maps_api_topic")

# The dashboard subscribes to all three so that live pipeline alerts (which are
# routed) and demo alerts (which are not) both reach the UI.
DASHBOARD_TOPICS = [KAFKA_TOPIC, FLEET_TOPIC, MAPS_TOPIC]

KAFKA_TIMEOUT_MS = _env_int("KAFKA_TIMEOUT_MS", 3000)

# --- Integrity -------------------------------------------------------------

ZK_SECRET_KEY = os.getenv("ZK_SECRET_KEY", "vision_zero_zk_secret").encode()

# --- Camera / inference ----------------------------------------------------

CAMERA_SOURCE: CameraSource = _env_camera_source("CAMERA_SOURCE", "0")
FRAME_WIDTH = _env_int("FRAME_WIDTH", 640)
FRAME_HEIGHT = _env_int("FRAME_HEIGHT", 480)
FPS = _env_float("FPS", 30.0)

MODEL_PATH = os.getenv("MODEL_PATH", "yolov8n.pt")
INFERENCE_SIZE = _env_int("INFERENCE_SIZE", 320)
DETECTION_CONFIDENCE = _env_float("DETECTION_CONFIDENCE", 0.35)

# A detection wider than this fraction of the frame is rejected as implausible
# rather than treated as an object 1-2m from the lens. See
# geometry.is_plausible_bbox for the false-positive this catches.
MAX_BBOX_WIDTH_FRAC = _env_float("MAX_BBOX_WIDTH_FRAC", 0.85)
SHOW_WINDOW = _env_bool("SHOW_WINDOW", False)

# Pinhole-camera focal length in pixels, used for monocular distance estimation.
# Calibrate with `scripts/benchmark.py --calibrate` for your own camera.
FOCAL_LENGTH_PX = _env_float("FOCAL_LENGTH_PX", 700.0)

# --- Tracking --------------------------------------------------------------

TRACK_MAX_AGE = _env_int("TRACK_MAX_AGE", 5)
TRACK_MIN_HITS = _env_int("TRACK_MIN_HITS", 2)
TRACK_IOU_THRESHOLD = _env_float("TRACK_IOU_THRESHOLD", 0.3)

# --- Alerting --------------------------------------------------------------

# Alert distances are in centimetres. The original defaults (300cm / 150cm)
# were physically meaningless for a vehicle -- a stop-sign warning three metres
# out arrives long after the driver needed it. These match the ballpark of real
# forward-collision-warning systems: advise around 30m, escalate around 15m.
DANGER_DISTANCE_CM = _env_float("DANGER_DISTANCE_CM", 3000.0)
CRITICAL_DISTANCE_CM = _env_float("CRITICAL_DISTANCE_CM", 1500.0)

# Time-to-collision threshold in seconds. ~2s is the usual FCW trigger point.
DANGER_TTC_SEC = _env_float("DANGER_TTC_SEC", 2.0)

CONF_THRESHOLD = _env_float("CONF_THRESHOLD", 35.0)
COOLDOWN_FRAMES = _env_int("COOLDOWN_FRAMES", 30)

# The distance filter's velocity state is noise for the first few frames, so
# time-to-collision is withheld until it has this many measurements.
MIN_UPDATES_FOR_TTC = _env_int("MIN_UPDATES_FOR_TTC", 5)

# Relative standard deviation of the monocular distance estimate. Because
# d = f*W/p, the error grows with d^2, so the distance filter scales its
# measurement noise with range rather than using a constant. 0.08 means a
# 40m estimate is treated as +/- ~3.2m.
DISTANCE_REL_SIGMA = _env_float("DISTANCE_REL_SIGMA", 0.08)

# Sanity clamp on reported closing speed.
MAX_PLAUSIBLE_SPEED_KMH = _env_float("MAX_PLAUSIBLE_SPEED_KMH", 200.0)

# Wrong-way (optical flow) detection.
# In-path target selection. A forward-collision warning should only fire for
# objects in the ego vehicle's lane; without this a busy road raises an alert
# for every vehicle in view. The corridor is a trapezoid, given as a fraction
# of frame width at the bottom of the frame (near) and at the top (far).
EGO_PATH_ENABLED = _env_bool("EGO_PATH_ENABLED", True)
EGO_PATH_NEAR_FRAC = _env_float("EGO_PATH_NEAR_FRAC", 0.6)
EGO_PATH_FAR_FRAC = _env_float("EGO_PATH_FAR_FRAC", 0.14)

WRONG_WAY_ENABLED = _env_bool("WRONG_WAY_ENABLED", True)
WRONG_WAY_FLOW_THRESHOLD = _env_float("WRONG_WAY_FLOW_THRESHOLD", 3.0)
WRONG_WAY_COOLDOWN_FRAMES = _env_int("WRONG_WAY_COOLDOWN_FRAMES", 90)

# --- Dashboard -------------------------------------------------------------

DASHBOARD_HOST = os.getenv("DASHBOARD_HOST", "0.0.0.0")
DASHBOARD_PORT = _env_int("DASHBOARD_PORT", 5000)

# --- Logging ---------------------------------------------------------------

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
