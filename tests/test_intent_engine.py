import pytest

from src.intent_engine import (
    SEVERITY_CRITICAL,
    SEVERITY_WARNING,
    IntentEngine,
    KalmanDistanceFilter,
)


def _detection(distance, track_id=1, label="STOP SIGN", conf=90.0, speed=30.0):
    return {
        "label": label, "conf": conf, "distance": distance,
        "track_id": track_id, "speed_kmh": speed,
    }


# Realistic road distances: an 80m approach at roughly 50km/h, which at 30fps
# closes about 46cm per frame.
START_CM = 8000.0
STEP_CM = 46.0


def _approach(engine, from_cm=START_CM, to_cm=500.0, step=STEP_CM,
              track_id=1, label="STOP SIGN"):
    """Feed a steady approach and return every alert raised."""
    alerts = []
    distance = from_cm
    while distance > to_cm:
        alert = engine.evaluate(_detection(distance, track_id, label))
        if alert is not None:
            alerts.append(alert)
        distance -= step
    return alerts


class TestKalmanDistanceFilter:
    def test_first_measurement_seeds_state(self):
        f = KalmanDistanceFilter()
        smoothed, velocity = f.update(500.0)
        assert smoothed == pytest.approx(500.0)
        assert velocity == pytest.approx(0.0)

    def test_velocity_is_negative_when_approaching(self):
        f = KalmanDistanceFilter()
        distance = 8000.0
        for _ in range(40):
            smoothed, velocity = f.update(distance)
            distance -= 46.0
        assert velocity < 0

    def test_velocity_is_positive_when_receding(self):
        f = KalmanDistanceFilter()
        distance = 2000.0
        for _ in range(40):
            smoothed, velocity = f.update(distance)
            distance += 46.0
        assert velocity > 0

    def test_not_ready_until_enough_measurements(self):
        f = KalmanDistanceFilter()
        assert not f.ready
        for _ in range(10):
            f.update(5000.0)
        assert f.ready

    def test_measurement_noise_grows_with_range(self):
        """Monocular distance error scales with d^2, so R must scale with range.

        With a constant R the filter over-trusted distant estimates and
        differencing them produced 250+ km/h closing speeds on real footage.
        """
        f = KalmanDistanceFilter()
        near = f._measurement_variance(500.0)
        far = f._measurement_variance(5000.0)
        assert far > near * 10

    def test_measurement_noise_has_a_floor(self):
        f = KalmanDistanceFilter(min_sigma_cm=25.0)
        assert f._measurement_variance(1.0) == pytest.approx(625.0)

    def test_noisy_distant_object_does_not_produce_absurd_velocity(self):
        """Regression: pixel jitter on a far object read as a huge closing speed."""
        import random

        random.seed(0)
        engine = IntentEngine(fps=30.0)
        f = engine._get_filter(("track", 1))
        for _ in range(60):
            # Stationary object at 40m with +/-2m of measurement jitter.
            _, velocity = f.update(4000.0 + random.uniform(-200, 200))

        assert engine._closing_speed_kmh(velocity) < 25.0


class TestTTC:
    def test_no_ttc_when_stationary(self):
        engine = IntentEngine(fps=30.0)
        assert engine._compute_ttc(500.0, 0.0) is None

    def test_no_ttc_when_receding(self):
        engine = IntentEngine(fps=30.0)
        assert engine._compute_ttc(500.0, 5.0) is None

    def test_ttc_matches_hand_calculation(self):
        """300cm away closing at 10cm/frame @30fps = 300cm/s -> 1.0s."""
        engine = IntentEngine(fps=30.0)
        assert engine._compute_ttc(300.0, -10.0) == pytest.approx(1.0, abs=0.01)

    def test_ttc_scales_with_frame_rate(self):
        slow = IntentEngine(fps=15.0)._compute_ttc(300.0, -10.0)
        fast = IntentEngine(fps=30.0)._compute_ttc(300.0, -10.0)
        assert slow == pytest.approx(2 * fast, abs=0.01)


class TestAlerting:
    def test_distant_sign_does_not_alert(self):
        engine = IntentEngine()
        assert engine.evaluate(_detection(9000.0)) is None

    def test_low_confidence_is_ignored(self):
        engine = IntentEngine()
        assert engine.evaluate(_detection(1000.0, conf=5.0)) is None

    def test_missing_distance_is_ignored(self):
        engine = IntentEngine()
        assert engine.evaluate(_detection(None)) is None

    def test_no_alert_on_the_first_frame_of_a_distant_track(self):
        """Regression: an unconverged velocity estimate produced a bogus TTC
        and fired a CRITICAL alert while the sign was still far away."""
        engine = IntentEngine()
        assert engine.evaluate(_detection(7000.0, track_id=1)) is None

    def test_close_sign_raises_alert(self):
        engine = IntentEngine()
        alerts = _approach(engine)
        assert alerts, "expected an alert while closing on a stop sign"
        assert alerts[0].event_type == "STOP SIGN"

    def test_non_critical_class_never_alerts(self):
        engine = IntentEngine()
        assert _approach(engine, label="TOASTER") == []

    def test_out_of_path_object_never_alerts(self):
        """A vehicle in another lane is tracked but must not warn the driver."""
        engine = IntentEngine()
        alerts = []
        distance = START_CM
        while distance > 500.0:
            det = _detection(distance, track_id=1)
            det["in_path"] = False
            alert = engine.evaluate(det)
            if alert:
                alerts.append(alert)
            distance -= STEP_CM
        assert alerts == []

    def test_in_path_object_still_alerts(self):
        engine = IntentEngine()
        alerts = []
        distance = START_CM
        while distance > 500.0:
            det = _detection(distance, track_id=1)
            det["in_path"] = True
            alert = engine.evaluate(det)
            if alert:
                alerts.append(alert)
            distance -= STEP_CM
        assert alerts

    def test_cooldown_suppresses_duplicate_alerts(self):
        """A single approach must not spam one alert per frame."""
        with_cooldown = len(_approach(IntentEngine(cooldown_frames=30)))
        without_cooldown = len(_approach(IntentEngine(cooldown_frames=0)))

        assert with_cooldown > 0
        assert with_cooldown < without_cooldown / 2

    def test_severity_field_is_populated(self):
        """Regression: severity was never set, so everything read as WARNING."""
        engine = IntentEngine()
        alerts = _approach(engine)
        assert alerts
        assert all(a.severity in {SEVERITY_WARNING, SEVERITY_CRITICAL} for a in alerts)

    def test_very_close_sign_is_critical(self):
        engine = IntentEngine(cooldown_frames=0)
        alerts = _approach(engine, to_cm=300.0)
        assert any(a.severity == SEVERITY_CRITICAL for a in alerts)
        assert any(a.breached for a in alerts)

    def test_far_alert_is_only_a_warning(self):
        """The first alert of a slow approach should advise, not scream."""
        engine = IntentEngine(cooldown_frames=0)
        # 15 km/h -> ~14cm/frame, so TTC stays above the 2s threshold for a while.
        alerts = _approach(engine, from_cm=4000.0, to_cm=2900.0, step=14.0)
        assert alerts
        assert alerts[0].severity == SEVERITY_WARNING

    def test_separate_tracks_do_not_share_cooldown(self):
        """Regression: cooldown keyed by label suppressed a second sign."""
        engine = IntentEngine(cooldown_frames=100000)
        first = _approach(engine, track_id=1)
        second = _approach(engine, track_id=2)

        assert first, "first track should alert"
        assert second, "second track was wrongly suppressed by the first's cooldown"

    def test_separate_tracks_have_independent_distance_filters(self):
        engine = IntentEngine()
        engine.evaluate(_detection(8000.0, track_id=1))
        engine.evaluate(_detection(2000.0, track_id=2))
        assert engine.tracked_count == 2

    def test_alert_carries_track_metadata(self):
        engine = IntentEngine()
        alerts = _approach(engine, track_id=77)
        assert alerts
        assert alerts[0].track_id == 77

    def test_reported_speed_matches_the_simulated_approach(self):
        """STEP_CM per frame at 30fps is ~50 km/h; the filter must recover it.

        The speed is derived from the Kalman velocity state, not from raw
        distance differencing, which used to report 250+ km/h on real footage.
        """
        engine = IntentEngine(fps=30.0)
        alerts = _approach(engine, track_id=77)
        expected = STEP_CM * 30.0 * 0.036
        assert alerts[0].speed_kmh == pytest.approx(expected, rel=0.15)

    def test_speed_is_clamped_to_a_plausible_range(self):
        engine = IntentEngine(fps=30.0)
        assert engine._closing_speed_kmh(-100000.0) <= 200.0

    def test_confidence_is_bounded(self):
        engine = IntentEngine(cooldown_frames=0)
        alerts = _approach(engine, to_cm=300.0)
        assert all(0 <= a.confidence <= 99.0 for a in alerts)

    def test_forget_releases_track_state(self):
        engine = IntentEngine()
        engine.evaluate(_detection(5000.0, track_id=5))
        assert engine.tracked_count == 1
        engine.forget(5)
        assert engine.tracked_count == 0

    def test_alert_serialises_to_dict(self):
        engine = IntentEngine()
        alerts = _approach(engine)
        payload = alerts[0].to_dict()
        assert set(payload) == {
            "event_type", "confidence", "distance", "ttc",
            "severity", "breached", "track_id", "speed_kmh",
        }
