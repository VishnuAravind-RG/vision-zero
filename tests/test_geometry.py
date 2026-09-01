import pytest

from src.geometry import (
    COCO_TARGET_CLASSES,
    canonical_label,
    ego_path_half_width,
    estimate_distance_cm,
    event_group,
    in_ego_path,
    is_critical,
    is_plausible_bbox,
    real_world_width_cm,
)


class TestCanonicalLabel:
    def test_maps_coco_sign_classes(self):
        assert canonical_label("stop sign") == "STOP SIGN"
        assert canonical_label("traffic light") == "TRAFFIC LIGHT"

    def test_maps_road_users(self):
        assert canonical_label("person") == "PEDESTRIAN"
        assert canonical_label("bicycle") == "BICYCLE"

    def test_maps_vehicles(self):
        """Vehicles are the primary forward-collision target and must be kept."""
        assert canonical_label("car") == "CAR"
        assert canonical_label("truck") == "TRUCK"
        assert canonical_label("bus") == "BUS"
        assert canonical_label("motorcycle") == "MOTORCYCLE"

    def test_is_case_insensitive(self):
        assert canonical_label("STOP SIGN") == "STOP SIGN"
        assert canonical_label("  Stop Sign  ") == "STOP SIGN"

    def test_drops_irrelevant_coco_classes(self):
        for label in ("toaster", "banana", "teddy bear", "potted plant"):
            assert canonical_label(label) is None

    def test_accepts_custom_model_classes(self):
        """A custom traffic-sign model's classes pass through uppercased."""
        assert canonical_label("speed limit 40") == "SPEED LIMIT 40"
        assert canonical_label("no entry") == "NO ENTRY"


class TestEventGroups:
    def test_groups_are_assigned(self):
        assert event_group("STOP SIGN") == "sign"
        assert event_group("CAR") == "vehicle"
        assert event_group("PEDESTRIAN") == "vulnerable"

    def test_unknown_class_is_other(self):
        assert event_group("SPACESHIP") == "other"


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

    def test_wide_vehicle_reads_as_further_than_a_pedestrian(self):
        """A car is far wider than a person, so the same pixel width means the
        car is much further away."""
        car = estimate_distance_cm(120.0, "CAR", 700.0)
        person = estimate_distance_cm(120.0, "PEDESTRIAN", 700.0)
        assert car > person * 3

    def test_invalid_inputs_return_none(self):
        assert estimate_distance_cm(0.0, "STOP SIGN", 700.0) is None
        assert estimate_distance_cm(-5.0, "STOP SIGN", 700.0) is None
        assert estimate_distance_cm(100.0, "STOP SIGN", 0.0) is None

    def test_unknown_class_uses_default_width(self):
        assert real_world_width_cm("SOMETHING NEW") == 60.0
        assert estimate_distance_cm(100.0, "SOMETHING NEW", 700.0) is not None


class TestEgoPath:
    W, H = 640, 480

    def _box(self, centre_x, base_y=440, w=60, h=40):
        return [centre_x - w / 2, base_y - h, centre_x + w / 2, base_y]

    def test_object_dead_ahead_is_in_path(self):
        assert in_ego_path(self._box(self.W / 2), self.W, self.H)

    def test_object_at_frame_edge_is_not_in_path(self):
        assert not in_ego_path(self._box(20), self.W, self.H)
        assert not in_ego_path(self._box(self.W - 20), self.W, self.H)

    def test_corridor_narrows_with_distance(self):
        """Perspective: the lane occupies fewer pixels further away."""
        near = ego_path_half_width(self.H, self.W, self.H, 0.6, 0.14)
        far = ego_path_half_width(0, self.W, self.H, 0.6, 0.14)
        assert far < near

    def test_offset_object_is_in_path_when_close_but_not_when_far(self):
        """An object one lane over enters the corridor only as it gets close."""
        offset = self.W / 2 + 130
        assert in_ego_path(self._box(offset, base_y=470), self.W, self.H)
        assert not in_ego_path(self._box(offset, base_y=30), self.W, self.H)

    def test_widening_the_corridor_admits_more_objects(self):
        box = self._box(self.W / 2 + 150)
        assert not in_ego_path(box, self.W, self.H, near_frac=0.3)
        assert in_ego_path(box, self.W, self.H, near_frac=1.2)

    def test_zero_height_frame_does_not_crash(self):
        assert ego_path_half_width(0, self.W, 0, 0.6, 0.14) > 0


class TestPlausibleBbox:
    def test_normal_sized_box_is_plausible(self):
        assert is_plausible_bbox(120.0, frame_width=640)

    def test_full_frame_box_is_rejected(self):
        """Regression: a spurious full-frame 'CAR' box reported 2m distance
        and fired 9 false CRITICAL alerts on real dashcam footage -- each on
        a fresh track ID since the box rarely survived past min_hits."""
        assert not is_plausible_bbox(638.0, frame_width=640)

    def test_boundary_is_inclusive(self):
        assert is_plausible_bbox(544.0, frame_width=640, max_frac=0.85)
        assert not is_plausible_bbox(545.0, frame_width=640, max_frac=0.85)

    def test_zero_frame_width_does_not_crash(self):
        assert is_plausible_bbox(100.0, frame_width=0)


class TestCriticalClasses:
    def test_signs_are_critical(self):
        assert is_critical("STOP SIGN")
        assert is_critical("TRAFFIC LIGHT")

    def test_road_users_are_critical(self):
        assert is_critical("PEDESTRIAN")
        assert is_critical("CAR")

    def test_unknown_class_is_not_critical(self):
        assert not is_critical("TOASTER")

    def test_every_mapped_class_is_critical(self):
        """Anything we bother to map must have a width and be able to alert."""
        for canonical in COCO_TARGET_CLASSES.values():
            assert is_critical(canonical), f"{canonical} should raise alerts"
            assert real_world_width_cm(canonical) > 0
