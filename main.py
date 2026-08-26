"""VISION-ZERO edge node entry point."""

from __future__ import annotations

import argparse
import os
import signal
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import settings  # noqa: E402
from src.logging_config import configure_logging, get_logger  # noqa: E402

log = get_logger("main")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="VISION-ZERO edge node - traffic sign detection and alerting",
    )
    parser.add_argument(
        "--source",
        default=None,
        help="Camera index, video file path, or RTSP URL (default: CAMERA_SOURCE)",
    )
    parser.add_argument(
        "--model", default=None, help="Path to a YOLO model (default: MODEL_PATH)"
    )
    parser.add_argument(
        "--show", action="store_true", help="Display an annotated preview window"
    )
    parser.add_argument(
        "--log-level", default=None, help="DEBUG, INFO, WARNING, ERROR"
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    configure_logging(args.log_level)

    if args.show:
        settings.SHOW_WINDOW = True

    source = args.source if args.source is not None else settings.CAMERA_SOURCE
    if isinstance(source, str) and source.isdigit():
        source = int(source)

    # Imported here so that --help works without cv2/ultralytics installed.
    from src.extractor import EphemeralExtractor
    from src.intent_engine import IntentEngine
    from src.kafka_egress import ZKKafkaEgress

    intent_engine = IntentEngine(fps=settings.FPS)
    kafka_egress = ZKKafkaEgress()
    extractor = EphemeralExtractor(
        camera_source=source,
        model_path=args.model or settings.MODEL_PATH,
    )

    def handle_shutdown(_sig, _frame):
        log.info("Shutdown signal received")
        extractor.stop()

    signal.signal(signal.SIGINT, handle_shutdown)
    signal.signal(signal.SIGTERM, handle_shutdown)

    log.info("VISION-ZERO edge node active (source=%r)", source)
    log.info("Detecting: STOP SIGN / TRAFFIC LIGHT / PEDESTRIAN")

    try:
        extractor.process_stream(intent_engine, kafka_egress)
    finally:
        kafka_egress.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
