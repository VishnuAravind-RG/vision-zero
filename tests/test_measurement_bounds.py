"""Regression tests for invalid detector measurements. Run with unittest discover."""

import math
import unittest

from src.geometry import estimate_distance_cm, in_ego_path, is_plausible_bbox


class MeasurementTests(unittest.TestCase):
    def test_bad_width_even_when_camera_size_unknown(self):
        for width in (0, -1, math.nan, math.inf, -math.inf):
            with self.subTest(width=width):
                self.assertFalse(is_plausible_bbox(width, 0))
                self.assertFalse(is_plausible_bbox(width, 640))
                self.assertIsNone(estimate_distance_cm(width, "CAR", 700))

    def test_invalid_calibration_or_unrepresentable_distance(self):
        for focal in (math.inf, math.nan, 1e308, 1e-12):
            self.assertIsNone(estimate_distance_cm(100, "CAR", focal))
        self.assertIsNone(estimate_distance_cm(1e-320, "CAR", 700))

    def test_invalid_coordinate_cannot_pass_corridor_check(self):
        for index in range(4):
            for bad in (math.nan, math.inf, -math.inf):
                box = [280, 100, 360, 300]
                box[index] = bad
                self.assertFalse(in_ego_path(box, 640, 480))

    def test_valid_measurements_keep_existing_boundaries(self):
        self.assertTrue(is_plausible_bbox(100, 0))
        self.assertTrue(is_plausible_bbox(544, 640))
        self.assertFalse(is_plausible_bbox(545, 640))
        self.assertTrue(in_ego_path([280, 100, 360, 300], 640, 480))
        self.assertEqual(estimate_distance_cm(150, "STOP SIGN", 700), 350.0)
