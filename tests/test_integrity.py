"""Tests for the tamper-evident alert proof.

The headline regression: the producer generated its proof from a randomised
commitment while the dashboard verified a plain HMAC, so the two could never
agree and every genuine live alert was reported as tampered. The round-trip
test below is what would have caught it.
"""

import pytest

from src.kafka_egress import (
    build_payload,
    generate_tamper_proof,
    verify_tamper_proof,
)

SECRET = b"test_secret_key"
OTHER_SECRET = b"a_different_key"


class TestProofRoundTrip:
    def test_generated_proof_verifies(self):
        """Regression: producer and verifier must agree."""
        proof = generate_tamper_proof("Road_Camera_1", "1711234567.891", SECRET)
        assert verify_tamper_proof("Road_Camera_1", "1711234567.891", proof, SECRET)

    def test_proof_is_deterministic(self):
        """Regression: the old scheme used a fresh random nonce each call."""
        a = generate_tamper_proof("cam", "123.0", SECRET)
        b = generate_tamper_proof("cam", "123.0", SECRET)
        assert a == b

    def test_payload_proof_verifies(self):
        payload = build_payload(
            camera_id="Road_Camera_2",
            event_type="STOP SIGN",
            confidence=91.4,
            secret_key=SECRET,
        )
        assert verify_tamper_proof(
            payload["location"], payload["timestamp"], payload["zk_proof"], SECRET
        )

    def test_proof_format(self):
        proof = generate_tamper_proof("cam", "1.0", SECRET)
        assert proof.startswith("0x")
        assert len(proof) == 66  # "0x" + 64 hex chars of SHA-256
        int(proof[2:], 16)  # must parse as hex


class TestTamperDetection:
    @pytest.fixture
    def signed(self):
        camera, timestamp = "Road_Camera_1", "1711234567.891"
        return camera, timestamp, generate_tamper_proof(camera, timestamp, SECRET)

    def test_corrupted_proof_is_rejected(self, signed):
        camera, timestamp, proof = signed
        tampered = "0xdeadbeef" + proof[10:]
        assert not verify_tamper_proof(camera, timestamp, tampered, SECRET)

    def test_altered_camera_is_rejected(self, signed):
        _, timestamp, proof = signed
        assert not verify_tamper_proof("Road_Camera_9", timestamp, proof, SECRET)

    def test_replayed_timestamp_is_rejected(self, signed):
        camera, _, proof = signed
        assert not verify_tamper_proof(camera, "1711299999.000", proof, SECRET)

    def test_wrong_secret_is_rejected(self, signed):
        camera, timestamp, proof = signed
        assert not verify_tamper_proof(camera, timestamp, proof, OTHER_SECRET)

    def test_empty_proof_is_rejected(self, signed):
        camera, timestamp, _ = signed
        assert not verify_tamper_proof(camera, timestamp, "", SECRET)

    def test_non_string_proof_is_rejected(self, signed):
        camera, timestamp, _ = signed
        assert not verify_tamper_proof(camera, timestamp, None, SECRET)
        assert not verify_tamper_proof(camera, timestamp, 12345, SECRET)

    def test_single_bit_flip_is_detected(self, signed):
        camera, timestamp, proof = signed
        flipped = "0" if proof[-1] != "0" else "1"
        assert not verify_tamper_proof(camera, timestamp, proof[:-1] + flipped, SECRET)


class TestPayloadShape:
    def test_contains_expected_fields(self):
        payload = build_payload(
            camera_id="cam", event_type="STOP SIGN", confidence=90.0,
            secret_key=SECRET, distance=185.0, ttc=1.4, breached=True,
            severity="CRITICAL", speed_kmh=42.0, track_id=7,
        )
        expected = {
            "event", "event_type", "severity", "confidence", "distance_cm",
            "ttc_seconds", "speed_kmh", "track_id", "breached", "location",
            "timestamp", "zk_proof",
        }
        assert set(payload) == expected
        assert payload["severity"] == "CRITICAL"
        assert payload["breached"] is True
        assert payload["track_id"] == 7

    def test_is_json_serialisable(self):
        import json

        payload = build_payload("cam", "STOP SIGN", 90.0, SECRET)
        assert json.loads(json.dumps(payload))["event_type"] == "STOP SIGN"
