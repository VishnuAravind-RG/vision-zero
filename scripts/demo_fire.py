"""Fire a single alert into Kafka -- valid, breaching, or deliberately tampered.

Useful for demoing the dashboard's proof verification without a camera:

    python scripts/demo_fire.py              # valid alert
    python scripts/demo_fire.py --breach     # valid, breaches danger threshold
    python scripts/demo_fire.py --tamper     # corrupted proof -> dashboard rejects
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from config.settings import KAFKA_BOOTSTRAP_SERVERS, KAFKA_TOPIC, ZK_SECRET_KEY  # noqa: E402
from src.kafka_egress import build_payload  # noqa: E402
from src.logging_config import configure_logging, get_logger  # noqa: E402

log = get_logger("demo_fire")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fire a demo alert into Kafka")
    parser.add_argument("--breach", action="store_true",
                        help="Mark the alert as breaching the danger threshold")
    parser.add_argument("--tamper", action="store_true",
                        help="Corrupt the proof so the dashboard rejects it")
    parser.add_argument("--sign", default="STOP SIGN", help="Sign type to report")
    parser.add_argument("--camera", default="Road_Camera_1", help="Camera ID")
    return parser.parse_args()


def main() -> int:
    configure_logging()
    args = parse_args()

    payload = build_payload(
        camera_id=args.camera,
        event_type=args.sign,
        confidence=91.4,
        secret_key=ZK_SECRET_KEY,
        distance=185.0,
        ttc=1.4 if args.breach else 3.2,
        breached=args.breach,
        severity="CRITICAL" if args.breach else "WARNING",
        speed_kmh=42.0,
        track_id=7,
        timestamp=str(time.time()),
    )

    if args.tamper:
        # Flip the leading bytes of an otherwise-valid proof.
        payload["zk_proof"] = "0xdeadbeef" + payload["zk_proof"][10:]

    try:
        from confluent_kafka import Producer
    except ImportError:
        log.error("confluent_kafka is not installed - cannot publish")
        return 1

    producer = Producer({"bootstrap.servers": KAFKA_BOOTSTRAP_SERVERS})
    producer.produce(KAFKA_TOPIC, value=json.dumps(payload))
    remaining = producer.flush(timeout=5)

    if remaining:
        log.error("Kafka did not accept the message - is the broker running?")
        return 1

    mode = "TAMPERED" if args.tamper else ("BREACH" if args.breach else "NORMAL")
    log.info("[%s] %s @ %s", mode, args.sign, args.camera)
    log.info("  distance=185cm ttc=%ss breached=%s", payload["ttc_seconds"], args.breach)
    log.info("  proof=%s...", payload["zk_proof"][:26])
    if args.tamper:
        log.info("  dashboard should show: TAMPERED - REJECTED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
