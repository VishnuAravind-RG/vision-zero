"""Run the full pipeline over a real video file and write an annotated result.

This is the offline demo: it exercises exactly the same detect -> track ->
Kalman -> alert path as the live camera, but against recorded footage, and
writes an annotated MP4 plus a JSON report of every alert raised.

    python scripts/run_video.py assets/people-walking.mp4
    python scripts/run_video.py assets/clip.mp4 --out demo.mp4 --max-frames 400
    python scripts/run_video.py assets/clip.mp4 --kafka   # also publish alerts
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import cv2  # noqa: E402

from config import settings  # noqa: E402
from src.intent_engine import IntentEngine  # noqa: E402
from src.logging_config import configure_logging, get_logger  # noqa: E402

log = get_logger("run_video")


class _NullEgress:
    """Collects alerts instead of publishing them."""

    def __init__(self) -> None:
        self.alerts: list[dict] = []

    def fire_alert(self, **kwargs) -> dict:
        self.alerts.append(kwargs)
        return kwargs

    def close(self) -> None:
        pass


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run VISION-ZERO over a video file")
    parser.add_argument("video", help="Path to the input video")
    parser.add_argument("--out", default=None, help="Annotated output video path")
    parser.add_argument("--report", default=None, help="JSON alert report path")
    parser.add_argument("--start", type=int, default=0, help="Start at this frame")
    parser.add_argument("--max-frames", type=int, default=0, help="0 = whole video")
    parser.add_argument("--stride", type=int, default=1, help="Process every Nth frame")
    parser.add_argument("--model", default=None, help="Override MODEL_PATH")
    parser.add_argument("--focal", type=float, default=None, help="Override FOCAL_LENGTH_PX")
    parser.add_argument("--kafka", action="store_true", help="Publish alerts to Kafka")
    parser.add_argument("--no-video", action="store_true", help="Skip writing output video")
    return parser.parse_args()


def main() -> int:
    configure_logging()
    args = parse_args()

    if not os.path.exists(args.video):
        log.error("No such video: %s", args.video)
        return 1

    if args.focal is not None:
        settings.FOCAL_LENGTH_PX = args.focal

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        log.error("Could not open %s", args.video)
        return 1

    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    log.info("Input: %s (%dx%d, %.1f fps, %d frames)", args.video,
             cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT),
             src_fps, total)

    # Imported here so --help works without torch installed.
    from src.extractor import EphemeralExtractor

    extractor = EphemeralExtractor(
        camera_source=args.video,
        model_path=args.model or settings.MODEL_PATH,
    )
    intent_engine = IntentEngine(fps=src_fps / max(1, args.stride))

    if args.kafka:
        from src.kafka_egress import ZKKafkaEgress

        egress = ZKKafkaEgress()
    else:
        egress = _NullEgress()

    out_path = args.out or (
        None if args.no_video
        else os.path.splitext(args.video)[0] + "_annotated.mp4"
    )
    writer = None
    if out_path:
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(
            out_path, fourcc, src_fps / max(1, args.stride),
            (settings.FRAME_WIDTH, settings.FRAME_HEIGHT),
        )

    if args.start:
        cap.set(cv2.CAP_PROP_POS_FRAMES, args.start)
        log.info("Starting at frame %d (t=%.1fs)", args.start, args.start / src_fps)

    all_alerts: list[dict] = []
    class_counts: Counter[str] = Counter()
    read = args.start
    started = time.perf_counter()

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            read += 1

            if args.stride > 1 and (read - 1 - args.start) % args.stride:
                continue

            frame = cv2.resize(frame, (settings.FRAME_WIDTH, settings.FRAME_HEIGHT))
            tracked, alerts = extractor.process_frame(frame, intent_engine)

            for trk in tracked:
                class_counts[trk["label"]] += 1

            for alert in alerts:
                extractor.publish(egress, alert)
                record = alert.to_dict()
                record["frame"] = extractor.frames_processed
                record["video_time_s"] = round(read / src_fps, 2)
                all_alerts.append(record)
                log.info(
                    "t=%5.1fs  %-14s #%-3s %6.1fm  TTC %-5s %s",
                    record["video_time_s"], alert.event_type, alert.track_id,
                    alert.distance / 100,
                    f"{alert.ttc:.1f}s" if alert.ttc else "-",
                    alert.severity,
                )

            elapsed = time.perf_counter() - started
            if elapsed > 0:
                extractor.measured_fps = extractor.frames_processed / elapsed

            if writer is not None:
                writer.write(extractor.annotate(frame, tracked, alerts))

            if args.max_frames and extractor.frames_processed >= args.max_frames:
                break
            if extractor.frames_processed % 100 == 0:
                log.info("  ... %d frames, %.1f FPS", extractor.frames_processed,
                         extractor.measured_fps)
    except KeyboardInterrupt:
        log.info("Interrupted")
    finally:
        cap.release()
        if writer is not None:
            writer.release()
        egress.close()

    wall = time.perf_counter() - started
    processed = extractor.frames_processed

    log.info("=" * 62)
    log.info("Processed %d frames in %.1fs (%.1f FPS)", processed, wall,
             processed / wall if wall else 0)
    log.info("Tracked detections by class: %s",
             dict(class_counts) or "none")
    log.info("Alerts raised: %d", len(all_alerts))
    by_severity = Counter(a["severity"] for a in all_alerts)
    for severity, count in by_severity.items():
        log.info("  %-9s %d", severity, count)
    if out_path:
        log.info("Annotated video: %s", out_path)

    report_path = args.report or (
        os.path.splitext(out_path)[0] + "_report.json" if out_path
        else "vision_zero_report.json"
    )
    report = {
        "video": args.video,
        "frames_processed": processed,
        "wall_seconds": round(wall, 2),
        "throughput_fps": round(processed / wall, 2) if wall else None,
        "model": args.model or settings.MODEL_PATH,
        "focal_length_px": settings.FOCAL_LENGTH_PX,
        "thresholds": {
            "danger_distance_cm": settings.DANGER_DISTANCE_CM,
            "critical_distance_cm": settings.CRITICAL_DISTANCE_CM,
            "danger_ttc_sec": settings.DANGER_TTC_SEC,
        },
        "tracked_detections_by_class": dict(class_counts),
        "alerts": all_alerts,
    }
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    log.info("Report: %s", report_path)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
