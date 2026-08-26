"""Drive the full alerting pipeline without a camera.

Synthesises a vehicle approaching a sign -- including realistic measurement
jitter -- and feeds it through the real IntentEngine and Kafka egress. This is
the fastest way to exercise the Kalman/TTC path end to end.

    python scripts/road_simulator.py
    python scripts/road_simulator.py --scenarios 3 --no-kafka
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import time
from collections.abc import Iterator

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from config.settings import FPS  # noqa: E402
from src.intent_engine import IntentEngine  # noqa: E402
from src.logging_config import configure_logging, get_logger  # noqa: E402

log = get_logger("road_simulator")

SIGNS = ["STOP SIGN", "TRAFFIC LIGHT", "PEDESTRIAN"]


def kmh_to_cm_per_frame(speed_kmh: float, fps: float = FPS) -> float:
    """Convert a road speed to the per-frame closing distance in centimetres."""
    return (speed_kmh / 0.036) / fps


def simulate_approach(
    sign_name: str,
    track_id: int,
    start_dist_cm: float = 8000.0,
    speed_kmh: float = 50.0,
    jitter_cm: float = 40.0,
    max_steps: int = 400,
) -> Iterator[dict]:
    """Yield detections for a vehicle closing on a sign at constant speed.

    Distances are realistic road distances: an 80m approach at 50km/h, with
    measurement jitter standing in for bounding-box noise.
    """
    distance = start_dist_cm
    step = kmh_to_cm_per_frame(speed_kmh)

    for _ in range(max_steps):
        if distance < 200:  # 2m -- the sign has effectively been passed
            break
        yield {
            "label": sign_name,
            "conf": round(random.uniform(78, 97), 1),
            "distance": round(distance + random.uniform(-jitter_cm, jitter_cm), 1),
            "track_id": track_id,
            "speed_kmh": round(speed_kmh, 1),
        }
        distance -= step


class _NullEgress:
    """Stands in for the Kafka egress when running with --no-kafka."""

    def fire_alert(self, **kwargs) -> dict:
        log.info(
            "[dry-run] %s id=%s %scm TTC:%ss severity=%s",
            kwargs.get("event_type"), kwargs.get("track_id"),
            kwargs.get("distance"), kwargs.get("ttc"), kwargs.get("severity"),
        )
        return kwargs

    def close(self) -> None:
        pass


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Simulate approaching traffic signs")
    parser.add_argument("--scenarios", type=int, default=0,
                        help="Number of approaches to run (0 = loop forever)")
    parser.add_argument("--no-kafka", action="store_true",
                        help="Log alerts instead of publishing them")
    parser.add_argument("--fast", action="store_true",
                        help="Skip the inter-frame delay")
    parser.add_argument("--seed", type=int, default=None, help="Seed for reproducibility")
    return parser.parse_args()


def main() -> int:
    configure_logging()
    args = parse_args()

    if args.seed is not None:
        random.seed(args.seed)

    intent_engine = IntentEngine(fps=FPS)
    if args.no_kafka:
        egress = _NullEgress()
    else:
        from src.kafka_egress import ZKKafkaEgress

        egress = ZKKafkaEgress()

    log.info("Road simulator active - simulating approaches to traffic signs")

    scenario = 0
    alerts = 0
    try:
        while args.scenarios == 0 or scenario < args.scenarios:
            sign = SIGNS[scenario % len(SIGNS)]
            start_dist = random.uniform(7000, 9000)
            speed_kmh = random.uniform(35, 65)
            track_id = 1000 + scenario

            log.info("Approaching %s from %.0fm at %.0f km/h (track #%d)",
                     sign, start_dist / 100, speed_kmh, track_id)

            for detection in simulate_approach(sign, track_id, start_dist, speed_kmh):
                alert = intent_engine.evaluate(detection)
                if alert is not None:
                    alerts += 1
                    egress.fire_alert(
                        camera_id=f"Road_Camera_{(scenario % 3) + 1}",
                        event_type=alert.event_type,
                        confidence=alert.confidence,
                        distance=alert.distance,
                        ttc=alert.ttc,
                        breached=alert.breached,
                        severity=alert.severity,
                        speed_kmh=alert.speed_kmh,
                        track_id=alert.track_id,
                    )
                if not args.fast:
                    time.sleep(0.05)

            intent_engine.forget(track_id)
            scenario += 1

            if args.scenarios == 0 or scenario < args.scenarios:
                pause = 0.2 if args.fast else random.uniform(2, 4)
                time.sleep(pause)
    except KeyboardInterrupt:
        log.info("Interrupted")
    finally:
        egress.close()
        log.info("Simulated %d approaches, raised %d alerts", scenario, alerts)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
