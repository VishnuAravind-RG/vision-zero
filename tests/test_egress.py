"""Tests for alert routing and offline degradation.

These run without a Kafka broker. When `confluent_kafka` is absent (or no
broker is reachable) the egress must keep working and log alerts rather than
crashing the detection pipeline.
"""

import itertools

import pytest

from config.settings import FLEET_TOPIC, MAPS_TOPIC
from src.kafka_egress import ZKKafkaEgress, verify_tamper_proof

SECRET = b"test_secret_key"


@pytest.fixture
def egress():
    return ZKKafkaEgress(bootstrap_servers="localhost:1", secret_key=SECRET)


class TestRouting:
    def test_breaching_alert_routes_to_fleet(self, egress):
        assert egress.route(breached=True) == FLEET_TOPIC

    def test_normal_alert_routes_to_maps(self, egress):
        assert egress.route(breached=False) == MAPS_TOPIC

    def test_explicit_topic_overrides_routing(self, egress):
        assert egress.route(breached=True, topic="custom_topic") == "custom_topic"


class TestOfflineDegradation:
    def test_fire_alert_does_not_raise_without_a_broker(self, egress):
        payload = egress.fire_alert(
            camera_id="Road_Camera_1", event_type="STOP SIGN", confidence=90.0,
            distance=1800.0, ttc=1.6, breached=True, severity="CRITICAL",
        )
        assert payload["event_type"] == "STOP SIGN"

    def test_offline_payload_is_still_correctly_signed(self, egress):
        """An alert built while offline must still verify once it is delivered."""
        payload = egress.fire_alert(camera_id="cam", event_type="STOP SIGN")
        assert verify_tamper_proof(
            payload["location"], payload["timestamp"], payload["zk_proof"], SECRET
        )

    def test_close_is_safe_without_a_producer(self, egress):
        egress.close()


class TestAlertContent:
    def test_metadata_is_preserved_in_payload(self, egress):
        payload = egress.fire_alert(
            camera_id="Road_Camera_2", event_type="PEDESTRIAN", confidence=88.0,
            distance=2400.0, ttc=2.2, breached=False, severity="WARNING",
            speed_kmh=48.0, track_id=12,
        )
        assert payload["location"] == "Road_Camera_2"
        assert payload["event_type"] == "PEDESTRIAN"
        assert payload["distance_cm"] == 2400.0
        assert payload["ttc_seconds"] == 2.2
        assert payload["speed_kmh"] == 48.0
        assert payload["track_id"] == 12
        assert payload["breached"] is False

    def test_each_alert_gets_a_distinct_timestamp_and_proof(self, egress, monkeypatch):
        """Regression: on a fast machine, two real time.time() calls back to
        back can round to the identical string, making this test flaky rather
        than actually verifying distinctness.

        `time` is a shared module singleton, so patching it here also affects
        stdlib `logging`'s internal timestamping for the log line `fire_alert`
        emits -- an infinite counter is used rather than a fixed 2-item
        iterator so any incidental extra calls don't raise StopIteration.
        """
        ticking_clock = (1000.0 + i * 0.001 for i in itertools.count())
        monkeypatch.setattr("src.kafka_egress.time.time", lambda: next(ticking_clock))

        first = egress.fire_alert(camera_id="cam", event_type="STOP SIGN")
        second = egress.fire_alert(camera_id="cam", event_type="STOP SIGN")
        assert first["timestamp"] != second["timestamp"]
        assert first["zk_proof"] != second["zk_proof"]
