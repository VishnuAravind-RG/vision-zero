import pytest

from src.geometry import (
    COCO_SIGN_CLASSES,
    canonical_label,
    estimate_distance_cm,
    is_critical,
    real_world_width_cm,
)


class TestCanonicalLabel:
    def test_maps_coco_sign_classes(self):
        assert canonical_label("stop sign") == "STOP SIGN"
        assert canonical_label("traffic light") == "TRAFFIC LIGHT"
        assert canonical_label("person") == "PEDESTRIAN"

    def test_is_case_insensitive(self):
        assert canonical_label("STOP SIGN") == "STOP SIGN"
        assert canonical_label("  Stop Sign  ") == "STOP SIGN"

    def test_drops_irrelevant_coco_classes(self):
        for label in ("car", "toaster", "banana", "teddy bear"):
            assert canonical_label(label) is None

    def test_accepts_custom_model_classes(self):
        """A custom traffic-sign model's classes pass through uppercased."""
        assert canonical_label("speed limit 40") == "SPEED LIMIT 40"
        assert canonical_label("no entry") == "NO ENTRY"


class TestDistanceEstimation:
    def test_matches_pinhole_formula(self):
        # 75cm wide sign, 700px focal length, 150px wide in frame -> 350cm
        assert estimate_distance_cm(150.0, "STOP SIGN", 700.0) == pytest.approx(350.0)

    def test_distance_grows_as_object_shrinks(self):
        near = estimate_distance_cm(200.0, "STOP SIGN", 700.0)
        far = estimate_distance_cm(50.0, "STOP SIGN", 700.0)
        assert far > near

    def test_uses_per_class_real_world_width(self):
        """A traffic light is narrower than a stop sign, so at the same pixel
        width it must be estimated as closer."""
        sign = estimate_distance_cm(100.0, "STOP SIGN", 700.0)
        light = estimate_distance_cm(100.0, "TRAFFIC LIGHT", 700.0)
        assert light < sign

    def test_invalid_inputs_return_none(self):
        assert estimate_distance_cm(0.0, "STOP SIGN", 700.0) is None
        assert estimate_distance_cm(-5.0, "STOP SIGN", 700.0) is None
        assert estimate_distance_cm(100.0, "STOP SIGN", 0.0) is None

    def test_unknown_class_uses_default_width(self):
        assert real_world_width_cm("SOMETHING NEW") == 60.0
        assert estimate_distance_cm(100.0, "SOMETHING NEW", 700.0) is not None


class TestCriticalClasses:
    def test_signs_are_critical(self):
        assert is_critical("STOP SIGN")
        assert is_critical("TRAFFIC LIGHT")
        assert is_critical("PEDESTRIAN")

    def test_unknown_class_is_not_critical(self):
        assert not is_critical("TOASTER")

    def test_every_coco_sign_class_is_critical(self):
        for canonical in COCO_SIGN_CLASSES.values():
            assert is_critical(canonical), f"{canonical} should raise alerts"
