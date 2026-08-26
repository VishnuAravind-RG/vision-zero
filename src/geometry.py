"""Class mapping and monocular distance estimation.

IMPORTANT — what the stock model can actually see
-------------------------------------------------
`yolov8n.pt` ships with COCO weights. COCO contains exactly three classes that
are relevant to a driver-assist system: `stop sign`, `traffic light` and
`person`. It does **not** contain "speed limit", "no entry", "yield",
"school zone", "pedestrian crossing" or a generic "sign" class.

An earlier version of this project filtered detections against a list of those
names. Because the model could never emit them, those entries silently matched
nothing and the pipeline only ever fired on stop signs and traffic lights while
appearing to support eight sign types. `COCO_SIGN_CLASSES` below is therefore
deliberately limited to what the stock model genuinely detects.

To detect real regulatory signs, train or download a traffic-sign model (e.g.
on GTSRB / Mapillary Traffic Sign) and point `MODEL_PATH` at it. Any class the
custom model reports is accepted automatically, using `DEFAULT_WIDTH_CM` for
distance unless a width is registered in `REAL_WORLD_WIDTH_CM`.
"""

from __future__ import annotations

# Canonical event names for the classes stock COCO weights can detect.
COCO_SIGN_CLASSES: dict[str, str] = {
    "stop sign": "STOP SIGN",
    "traffic light": "TRAFFIC LIGHT",
    "person": "PEDESTRIAN",
}

# Approximate real-world widths, used for the pinhole distance estimate.
# Keys are canonical event names.
REAL_WORLD_WIDTH_CM: dict[str, float] = {
    "STOP SIGN": 75.0,        # standard octagon
    "TRAFFIC LIGHT": 30.0,    # single-aspect housing
    "PEDESTRIAN": 45.0,       # shoulder width
    "SPEED LIMIT": 60.0,
    "NO ENTRY": 60.0,
    "YIELD": 75.0,
    "SCHOOL ZONE": 60.0,
    "PEDESTRIAN CROSSING": 60.0,
    "WARNING": 60.0,
}

DEFAULT_WIDTH_CM = 60.0

# Classes that should raise an alert when they get close. Everything the model
# reports is tracked, but only these fire.
CRITICAL_EVENTS: frozenset[str] = frozenset(REAL_WORLD_WIDTH_CM)


def canonical_label(raw_label: str) -> str | None:
    """Map a model class name to a canonical event name.

    Returns `None` for classes that are not driver-relevant (car, bicycle,
    handbag, ...) so the caller can drop them.
    """
    key = raw_label.strip().lower()

    if key in COCO_SIGN_CLASSES:
        return COCO_SIGN_CLASSES[key]

    # A custom traffic-sign model: accept its class name as-is if it looks like
    # a sign rather than a COCO object we deliberately ignore.
    if key in _IGNORED_COCO_CLASSES:
        return None

    return key.upper()


# COCO classes that a custom model will not emit but the stock model will, and
# which are not driver-assist targets.
_IGNORED_COCO_CLASSES: frozenset[str] = frozenset({
    "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "fire hydrant", "parking meter", "bench", "bird", "cat", "dog", "horse",
    "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack",
    "umbrella", "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard",
    "sports ball", "kite", "baseball bat", "baseball glove", "skateboard",
    "surfboard", "tennis racket", "bottle", "wine glass", "cup", "fork",
    "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair",
    "couch", "potted plant", "bed", "dining table", "toilet", "tv", "laptop",
    "mouse", "remote", "keyboard", "cell phone", "microwave", "oven",
    "toaster", "sink", "refrigerator", "book", "clock", "vase", "scissors",
    "teddy bear", "hair drier", "toothbrush",
})


def real_world_width_cm(event_label: str) -> float:
    """Real-world width for a canonical event name, with a sane fallback."""
    return REAL_WORLD_WIDTH_CM.get(event_label.upper(), DEFAULT_WIDTH_CM)


def estimate_distance_cm(
    bbox_width_px: float,
    event_label: str,
    focal_length_px: float,
) -> float | None:
    """Estimate distance to an object from its apparent width.

    Uses the pinhole relation `distance = (real_width * focal_length) / pixel_width`.

    This is a monocular estimate and inherits every weakness of one: it assumes
    the object is the canonical size for its class, is fully visible, and is
    roughly perpendicular to the camera. It is smoothed downstream by a Kalman
    filter, which is what makes the derived time-to-collision usable.

    Returns `None` when the estimate would be meaningless.
    """
    if bbox_width_px <= 0 or focal_length_px <= 0:
        return None

    width_cm = real_world_width_cm(event_label)
    return round((width_cm * focal_length_px) / bbox_width_px, 1)


def is_critical(event_label: str) -> bool:
    """Whether this event type should raise a driver alert."""
    return event_label.upper() in CRITICAL_EVENTS
