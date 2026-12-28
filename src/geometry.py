"""Class mapping and monocular distance estimation.

What the stock model can actually see
-------------------------------------
`yolov8n.pt` ships with COCO weights. COCO contains no regulatory-sign classes
-- no "speed limit", "no entry", "yield" or "school zone". It does contain the
three things a collision-warning system cares about most: other **vehicles**,
**pedestrians**, and two sign-ish classes (`stop sign`, `traffic light`).

An earlier version of this project filtered detections against a list of eight
sign names, six of which the model could never emit, so they silently matched
nothing. It also discarded vehicles entirely -- which is backwards for driver
assistance, since the vehicle ahead is the primary collision target.

`COCO_TARGET_CLASSES` below is therefore limited to what the stock model
genuinely detects, and covers all three target groups.

To detect real regulatory signs, train or download a traffic-sign model (e.g.
on GTSRB / Mapillary Traffic Sign) and point `MODEL_PATH` at it. Any class a
custom model reports is accepted automatically, using `DEFAULT_WIDTH_CM` for
distance unless a width is registered in `REAL_WORLD_WIDTH_CM`.
"""

from __future__ import annotations

import math

# Canonical event names for the classes stock COCO weights can detect.
COCO_TARGET_CLASSES: dict[str, str] = {
    # Signage
    "stop sign": "STOP SIGN",
    "traffic light": "TRAFFIC LIGHT",
    # Vulnerable road users
    "person": "PEDESTRIAN",
    "bicycle": "BICYCLE",
    # Vehicles -- the primary forward-collision targets
    "car": "CAR",
    "motorcycle": "MOTORCYCLE",
    "bus": "BUS",
    "truck": "TRUCK",
    "train": "TRAIN",
}

# Backwards-compatible alias for the original name.
COCO_SIGN_CLASSES = COCO_TARGET_CLASSES

# Approximate real-world widths, used for the pinhole distance estimate.
# Keys are canonical event names. Vehicle widths are typical track widths;
# pedestrian is shoulder width.
REAL_WORLD_WIDTH_CM: dict[str, float] = {
    # Signage
    "STOP SIGN": 75.0,        # standard octagon
    "TRAFFIC LIGHT": 30.0,    # single-aspect housing
    "SPEED LIMIT": 60.0,
    "NO ENTRY": 60.0,
    "YIELD": 75.0,
    "SCHOOL ZONE": 60.0,
    "PEDESTRIAN CROSSING": 60.0,
    "WARNING": 60.0,
    # Road users
    "PEDESTRIAN": 45.0,
    "BICYCLE": 60.0,
    "MOTORCYCLE": 80.0,
    "CAR": 180.0,
    "BUS": 255.0,
    "TRUCK": 250.0,
    "TRAIN": 300.0,
}

DEFAULT_WIDTH_CM = 60.0

# Classes that should raise an alert when they get close. Everything the model
# reports is tracked, but only these fire.
CRITICAL_EVENTS: frozenset[str] = frozenset(REAL_WORLD_WIDTH_CM)

# Coarse grouping, used for reporting and for the dashboard legend.
EVENT_GROUPS: dict[str, str] = {
    "STOP SIGN": "sign",
    "TRAFFIC LIGHT": "sign",
    "SPEED LIMIT": "sign",
    "NO ENTRY": "sign",
    "YIELD": "sign",
    "SCHOOL ZONE": "sign",
    "PEDESTRIAN CROSSING": "sign",
    "WARNING": "sign",
    "PEDESTRIAN": "vulnerable",
    "BICYCLE": "vulnerable",
    "MOTORCYCLE": "vehicle",
    "CAR": "vehicle",
    "BUS": "vehicle",
    "TRUCK": "vehicle",
    "TRAIN": "vehicle",
}

# COCO classes the stock model will emit that are not driver-assist targets.
_IGNORED_COCO_CLASSES: frozenset[str] = frozenset({
    "airplane", "boat", "fire hydrant", "parking meter", "bench", "bird",
    "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase",
    "frisbee", "skis", "snowboard", "sports ball", "kite", "baseball bat",
    "baseball glove", "skateboard", "surfboard", "tennis racket", "bottle",
    "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple",
    "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut",
    "cake", "chair", "couch", "potted plant", "bed", "dining table", "toilet",
    "tv", "laptop", "mouse", "remote", "keyboard", "cell phone", "microwave",
    "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase",
    "scissors", "teddy bear", "hair drier", "toothbrush",
})


def canonical_label(raw_label: str) -> str | None:
    """Map a model class name to a canonical event name.

    Returns `None` for classes that are not driver-relevant, so the caller can
    drop them.
    """
    key = raw_label.strip().lower()

    if key in COCO_TARGET_CLASSES:
        return COCO_TARGET_CLASSES[key]

    if key in _IGNORED_COCO_CLASSES:
        return None

    # A custom traffic-sign model: accept its class name as-is.
    return key.upper()


def real_world_width_cm(event_label: str) -> float:
    """Real-world width for a canonical event name, with a sane fallback."""
    return REAL_WORLD_WIDTH_CM.get(event_label.upper(), DEFAULT_WIDTH_CM)


def event_group(event_label: str) -> str:
    """Coarse category: sign, vehicle, vulnerable, or other."""
    return EVENT_GROUPS.get(event_label.upper(), "other")


def estimate_distance_cm(
    bbox_width_px: float,
    event_label: str,
    focal_length_px: float,
) -> float | None:
    """Estimate distance to an object from its apparent width.

    Uses the pinhole relation `distance = (real_width * focal_length) / pixel_width`.

    This is a monocular estimate and inherits every weakness of one: it assumes
    the object is the canonical size for its class, is fully visible, and is
    roughly perpendicular to the camera. Accuracy also depends on `focal_length_px`
    being calibrated for the actual camera -- see `scripts/benchmark.py --calibrate`.
    It is smoothed downstream by a Kalman filter, which is what makes the
    derived time-to-collision usable.

    Returns `None` when the estimate would be meaningless.
    """
    if not math.isfinite(bbox_width_px) or not math.isfinite(focal_length_px):
        return None
    if bbox_width_px <= 0 or focal_length_px <= 0:
        return None

    width_cm = real_world_width_cm(event_label)
    distance = (width_cm * focal_length_px) / bbox_width_px
    if not math.isfinite(distance):
        return None
    rounded = round(distance, 1)
    return rounded if rounded > 0 else None


def is_critical(event_label: str) -> bool:
    """Whether this event type should raise a driver alert."""
    return event_label.upper() in CRITICAL_EVENTS


def is_plausible_bbox(
    bbox_width_px: float,
    frame_width: int,
    max_frac: float = 0.85,
) -> bool:
    """Reject boxes that span an implausible fraction of the frame width.

    A real object edge-to-edge across the whole sensor means the camera is
    essentially touching it -- outside any scenario a forward-facing dashcam
    encounters. In practice this pattern shows up from glare, a windshield
    reflection, or a washed-out sky misclassified at low confidence. A full-frame box can
    imply a dangerously short range. Filter it before the tracker assigns an ID.
    """
    if not math.isfinite(bbox_width_px) or bbox_width_px <= 0:
        return False
    if frame_width <= 0:
        return True
    return bbox_width_px <= max_frac * frame_width


def ego_path_half_width(
    y: float,
    frame_width: int,
    frame_height: int,
    near_frac: float,
    far_frac: float,
) -> float:
    """Half-width of the ego corridor at image row `y`, in pixels.

    The corridor is a trapezoid: wide at the bottom of the frame (close to the
    vehicle) and narrow toward the horizon, approximating the lane ahead under
    perspective.
    """
    if frame_height <= 0:
        return frame_width * near_frac / 2.0

    # 0 at the top of the frame, 1 at the bottom.
    depth = min(1.0, max(0.0, y / frame_height))
    frac = far_frac + (near_frac - far_frac) * depth
    return frame_width * frac / 2.0


def in_ego_path(
    bbox: tuple[float, float, float, float] | list[float],
    frame_width: int,
    frame_height: int,
    near_frac: float = 0.6,
    far_frac: float = 0.14,
) -> bool:
    """Whether a detection lies in the ego vehicle's forward path.

    A forward-collision system warns about the target *in your lane*, not every
    object in view. Without this, a busy road produces an alert for every
    vehicle on screen, which is noise rather than assistance.

    The test uses the bottom-centre of the box -- where the object meets the
    road -- against a perspective corridor.
    """
    x1, y1, x2, y2 = bbox[0], bbox[1], bbox[2], bbox[3]
    if not all(math.isfinite(value) for value in (x1, y1, x2, y2)):
        return False
    centre_x = (x1 + x2) / 2.0
    base_y = max(y1, y2)

    half = ego_path_half_width(base_y, frame_width, frame_height, near_frac, far_frac)
    return abs(centre_x - frame_width / 2.0) <= half
