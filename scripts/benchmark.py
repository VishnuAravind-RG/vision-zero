"""Measure inference and tracking latency, and calibrate focal length.

    python scripts/benchmark.py                    # detection + tracking latency
    python scripts/benchmark.py --tracker-only     # no model needed
    python scripts/benchmark.py --calibrate 220 148 75
        (known distance cm, measured pixel width, real object width cm)

Repeat --calibrate for measurements taken with the same camera and resolution.
Example: --calibrate 200 150 50 --calibrate 300 100 50 --calibrate 400 100 50
The median is 600 px. The final observation differs by 33.3%. Remeasure it
before using the estimate. The spread describes agreement, not ground truth.

Numbers quoted in the README were produced with this script; re-run it on your
own hardware rather than trusting them.
"""

from __future__ import annotations

import argparse
import logging
import math
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import numpy as np  # noqa: E402

from src.logging_config import configure_logging  # noqa: E402
from src.sort_tracker import SORTTracker  # noqa: E402

log = logging.getLogger("benchmark")


def _summarise(name: str, samples_ms: list[float]) -> None:
    if not samples_ms:
        log.warning("%s: no samples", name)
        return
    ordered = sorted(samples_ms)
    p95 = ordered[int(len(ordered) * 0.95) - 1] if len(ordered) > 1 else ordered[0]
    mean = statistics.fmean(samples_ms)
    log.info(
        "%-18s mean %6.2f ms | median %6.2f ms | p95 %6.2f ms | %.1f FPS",
        name, mean, statistics.median(samples_ms), p95, 1000.0 / mean if mean else 0.0,
    )


def bench_tracker(frames: int = 300, objects: int = 4) -> None:
    """Time the SORT update loop on synthetic detections."""
    tracker = SORTTracker()
    samples: list[float] = []

    for f in range(frames):
        detections = []
        for i in range(objects):
            x = 50 + i * 120 + (f % 30)
            y = 100 + (f % 20)
            detections.append({
                "x1": float(x), "y1": float(y),
                "x2": float(x + 60), "y2": float(y + 60),
                "label": "STOP SIGN", "conf": 90.0, "distance": 800.0 - f * 2,
            })

        start = time.perf_counter()
        tracker.update(detections)
        samples.append((time.perf_counter() - start) * 1000)

    _summarise(f"SORT ({objects} obj)", samples)


def bench_detection(frames: int = 60, model_path: str | None = None,
                    imgsz: int = 320) -> None:
    """Time YOLO inference on synthetic frames."""
    try:
        from ultralytics import YOLO
    except ImportError:
        log.warning("ultralytics not installed - skipping detection benchmark")
        return

    from config.settings import INFERENCE_SIZE, MODEL_PATH

    model = YOLO(model_path or MODEL_PATH)
    imgsz = imgsz or INFERENCE_SIZE
    rng = np.random.default_rng(0)
    frame = rng.integers(0, 255, (480, 640, 3), dtype=np.uint8)

    # Warm up: the first call includes lazy initialisation.
    for _ in range(3):
        model(frame, verbose=False, imgsz=imgsz)

    samples: list[float] = []
    for _ in range(frames):
        start = time.perf_counter()
        model(frame, verbose=False, imgsz=imgsz)
        samples.append((time.perf_counter() - start) * 1000)

    _summarise(f"YOLO @ {imgsz}px", samples)


def calibration_report(samples):
    """Return the median focal length and each sample's relative deviation."""
    estimates = []
    for index, (distance, pixels, width) in enumerate(samples, start=1):
        if not all(math.isfinite(x) and x > 0 for x in (distance, pixels, width)):
            raise ValueError(f"Sample {index} needs three positive finite measurements")
        focal = pixels * distance / width
        if not math.isfinite(focal) or round(focal, 1) <= 0:
            raise ValueError(f"Sample {index} yields an unusable focal length")
        estimates.append(focal)
    if not estimates:
        raise ValueError("At least one measurement is required")
    median = statistics.median(estimates)
    if not math.isfinite(median):
        raise ValueError("Focal length is out of range")
    return median, [100 * (value / median - 1) for value in estimates]


def calibrate(known_distance_cm: float, pixel_width: float, real_width_cm: float, *more) -> None:
    """Keep the single measurement API and accept additional measurement triples."""
    focal, errors = calibration_report([(known_distance_cm, pixel_width, real_width_cm), *more])
    if more:
        for number, error in enumerate(errors, 1):
            log.info("Sample %d relative to median: %+.1f%%", number, error)
        log.info("Median absolute deviation: %.1f%%", statistics.median(map(abs, errors)))
    log.info("Focal length: %.1f px", focal)
    log.info("Set FOCAL_LENGTH_PX=%.1f in your .env", focal)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="VISION-ZERO benchmarks")
    parser.add_argument("--frames", type=int, default=60, help="Detection frames to time")
    parser.add_argument("--tracker-frames", type=int, default=300)
    parser.add_argument("--objects", type=int, default=4)
    parser.add_argument("--imgsz", type=int, default=320)
    parser.add_argument("--model", default=None)
    parser.add_argument("--tracker-only", action="store_true",
                        help="Skip detection (no model download required)")
    parser.add_argument("--calibrate", action="append", nargs=3, type=float, metavar=("DIST_CM", "PX_W", "REAL_W"),
                        help="Repeat for each observation at the same image resolution")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    configure_logging(level=os.getenv("LOG_LEVEL", "INFO") if args.calibrate else None)

    if args.calibrate:
        try:
            calibrate(*args.calibrate[0], *args.calibrate[1:])
        except ValueError as exc:
            log.error("%s", exc)
            return 2
        return 0

    log.info("Running benchmarks (hardware-dependent; re-run locally)")
    bench_tracker(frames=args.tracker_frames, objects=args.objects)

    if not args.tracker_only:
        bench_detection(frames=args.frames, model_path=args.model, imgsz=args.imgsz)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
