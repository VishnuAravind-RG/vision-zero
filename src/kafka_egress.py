"""Publishes alerts to Kafka with a tamper-evident proof attached.

Integrity model
---------------
Every alert carries an HMAC-SHA256 over `SIGN_{camera_id}_{timestamp}` keyed by
a shared secret. The dashboard recomputes it on receipt and compares in
constant time, so a corrupted or forged alert is detectable in transit.

This is a message authentication code, not a zero-knowledge proof. The field is
still named `zk_proof` for wire compatibility with the existing dashboard, but
the naming is historical -- see README for the honest description.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any

from config.settings import (
    FLEET_TOPIC,
    KAFKA_BOOTSTRAP_SERVERS,
    KAFKA_TIMEOUT_MS,
    MAPS_TOPIC,
    ZK_SECRET_KEY,
)
from src.logging_config import get_logger

log = get_logger(__name__)

PROOF_PREFIX = "SIGN"


def build_proof_payload(camera_id: str, timestamp: str) -> bytes:
    """The exact byte string both producer and verifier must agree on."""
    return f"{PROOF_PREFIX}_{camera_id}_{timestamp}".encode()


def generate_tamper_proof(camera_id: str, timestamp: str, secret_key: bytes) -> str:
    """HMAC-SHA256 proof for an alert, as a `0x`-prefixed hex string."""
    digest = hmac.new(secret_key, build_proof_payload(camera_id, timestamp), hashlib.sha256)
    return f"0x{digest.hexdigest()}"


def verify_tamper_proof(
    camera_id: str, timestamp: str, received_proof: str, secret_key: bytes
) -> bool:
    """Constant-time verification of an alert's proof."""
    if not isinstance(received_proof, str):
        return False
    expected = generate_tamper_proof(camera_id, timestamp, secret_key)
    return hmac.compare_digest(expected, received_proof)


def build_payload(
    camera_id: str,
    event_type: str,
    confidence: float,
    secret_key: bytes,
    distance: float | None = None,
    ttc: float | None = None,
    breached: bool = False,
    severity: str = "WARNING",
    speed_kmh: float = 0.0,
    track_id: int | None = None,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """Assemble a signed alert payload."""
    timestamp = timestamp if timestamp is not None else str(time.time())
    return {
        "event": "TrafficSign",
        "event_type": event_type,
        "severity": severity,
        "confidence": round(float(confidence), 1),
        "distance_cm": distance,
        "ttc_seconds": ttc,
        "speed_kmh": speed_kmh,
        "track_id": track_id,
        "breached": breached,
        "location": camera_id,
        "timestamp": timestamp,
        "zk_proof": generate_tamper_proof(camera_id, timestamp, secret_key),
    }


class ZKKafkaEgress:
    """Kafka producer for signed alerts.

    If no broker is reachable the pipeline keeps running and alerts are logged
    instead of published -- a demo with a dead broker should still show
    detection working rather than crashing on the first alert.
    """

    def __init__(self, bootstrap_servers: str = KAFKA_BOOTSTRAP_SERVERS,
                 secret_key: bytes = ZK_SECRET_KEY) -> None:
        self.secret_key = secret_key
        self.producer = None
        self.sent = 0
        self.failed = 0

        try:
            from confluent_kafka import Producer

            self.producer = Producer({
                "bootstrap.servers": bootstrap_servers,
                "socket.timeout.ms": KAFKA_TIMEOUT_MS,
                "message.timeout.ms": KAFKA_TIMEOUT_MS,
            })
            log.info("Kafka producer ready (%s)", bootstrap_servers)
        except ImportError:
            log.warning("confluent_kafka not installed - alerts will only be logged")
        except Exception as exc:  # pragma: no cover - broker-dependent
            log.warning("Kafka producer unavailable (%s) - alerts will only be logged", exc)

    def route(self, breached: bool, topic: str | None = None) -> str:
        """Breaching alerts go to the fleet topic, the rest to the maps topic."""
        if topic:
            return topic
        return FLEET_TOPIC if breached else MAPS_TOPIC

    def fire_alert(
        self,
        camera_id: str,
        event_type: str = "SIGN",
        confidence: float = 100.0,
        distance: float | None = None,
        ttc: float | None = None,
        breached: bool = False,
        topic: str | None = None,
        severity: str = "WARNING",
        speed_kmh: float = 0.0,
        track_id: int | None = None,
    ) -> dict[str, Any]:
        """Sign and publish an alert. Returns the payload that was built."""
        payload = build_payload(
            camera_id=camera_id,
            event_type=event_type,
            confidence=confidence,
            secret_key=self.secret_key,
            distance=distance,
            ttc=ttc,
            breached=breached,
            severity=severity,
            speed_kmh=speed_kmh,
            track_id=track_id,
        )

        target_topic = self.route(breached, topic)
        tag = "fleet_hr" if breached else "maps_api"

        if self.producer is None:
            self.failed += 1
            log.info(
                "[offline->%s] %s id=%s %scm TTC:%ss %skm/h",
                tag, event_type, track_id, distance, ttc, speed_kmh,
            )
            return payload

        try:
            self.producer.produce(target_topic, value=json.dumps(payload))
            remaining = self.producer.flush(timeout=KAFKA_TIMEOUT_MS / 1000)
            if remaining == 0:
                self.sent += 1
                log.info(
                    "[%s] %s id=%s %scm TTC:%ss %skm/h proof=%s...",
                    tag, event_type, track_id, distance, ttc, speed_kmh,
                    payload["zk_proof"][:18],
                )
            else:
                self.failed += 1
                log.warning("Kafka flush left %d message(s) undelivered", remaining)
        except Exception as exc:  # pragma: no cover - broker-dependent
            self.failed += 1
            log.warning("Failed to publish alert: %s", exc)

        return payload

    def close(self) -> None:
        if self.producer is not None:
            try:
                self.producer.flush(timeout=KAFKA_TIMEOUT_MS / 1000)
            except Exception:  # pragma: no cover
                pass
        log.info("Egress closed - %d sent, %d failed", self.sent, self.failed)
