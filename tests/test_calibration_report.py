import math
import unittest

from scripts.benchmark import calibration_report


class CalibrationTests(unittest.TestCase):
    def test_single_sample(self):
        self.assertEqual(calibration_report([(220, 148, 75)])[1], [0])
        self.assertAlmostEqual(calibration_report([(220, 148, 75)])[0], 434.13333333)

    def test_outlier_is_visible_without_moving_the_median(self):
        focal, errors = calibration_report([(200, 150, 50), (300, 100, 50), (400, 100, 50)])
        self.assertEqual(focal, 600)
        self.assertAlmostEqual(errors[-1], 100 / 3)

    def test_even_median(self):
        self.assertEqual(calibration_report([(100, 20, 10), (100, 40, 10)])[0], 300)

    def test_invalid_samples_are_identified(self):
        with self.assertRaises(ValueError):
            calibration_report([])
        for invalid in (0, -1, math.nan, math.inf, 1e308):
            with self.assertRaisesRegex(ValueError, "Sample 2"):
                calibration_report([(100, 20, 10), (100, invalid, 10)])
