import numpy as np
import pytest

from src.sort_tracker import SORTTracker, associate_detections, iou


def _det(x, y, size=60, label="STOP SIGN", distance=500.0, conf=90.0):
    return {
        "x1": float(x), "y1": float(y),
        "x2": float(x + size), "y2": float(y + size),
        "label": label, "conf": conf, "distance": distance,
    }


@pytest.fixture(autouse=True)
def _reset_ids():
    SORTTracker.reset_ids()


class TestIoU:
    def test_identical_boxes(self):
        assert iou([0, 0, 10, 10], [0, 0, 10, 10]) == pytest.approx(1.0)

    def test_disjoint_boxes(self):
        assert iou([0, 0, 10, 10], [50, 50, 60, 60]) == 0.0

    def test_partial_overlap(self):
        # 50% overlap in x, full in y -> intersection 50, union 150
        assert iou([0, 0, 10, 10], [5, 0, 15, 10]) == pytest.approx(50 / 150)

    def test_degenerate_box_does_not_divide_by_zero(self):
        assert iou([0, 0, 0, 0], [0, 0, 0, 0]) == 0.0


class TestAssociation:
    def test_no_trackers_leaves_all_detections_unmatched(self):
        dets = np.array([[0, 0, 10, 10]], dtype=float)
        matched, un_det, un_trk = associate_detections(dets, np.empty((0, 4)))
        assert len(matched) == 0
        assert list(un_det) == [0]
        assert len(un_trk) == 0

    def test_no_detections_leaves_all_trackers_unmatched(self):
        trks = np.array([[0, 0, 10, 10]], dtype=float)
        matched, un_det, un_trk = associate_detections(np.empty((0, 4)), trks)
        assert len(matched) == 0
        assert len(un_det) == 0
        assert list(un_trk) == [0]

    def test_matches_overlapping_pair(self):
        dets = np.array([[0, 0, 10, 10]], dtype=float)
        trks = np.array([[1, 1, 11, 11]], dtype=float)
        matched, un_det, un_trk = associate_detections(dets, trks, iou_threshold=0.3)
        assert matched.tolist() == [[0, 0]]
        assert len(un_det) == 0 and len(un_trk) == 0

    def test_below_threshold_is_not_matched(self):
        dets = np.array([[0, 0, 10, 10]], dtype=float)
        trks = np.array([[9, 9, 19, 19]], dtype=float)
        matched, un_det, un_trk = associate_detections(dets, trks, iou_threshold=0.5)
        assert len(matched) == 0
        assert list(un_det) == [0]
        assert list(un_trk) == [0]

    def test_assigns_each_detection_to_nearest_track(self):
        dets = np.array([[0, 0, 10, 10], [100, 100, 110, 110]], dtype=float)
        trks = np.array([[100, 100, 110, 110], [0, 0, 10, 10]], dtype=float)
        matched, un_det, un_trk = associate_detections(dets, trks, iou_threshold=0.3)
        assert sorted(matched.tolist()) == [[0, 1], [1, 0]]
        assert len(un_det) == 0 and len(un_trk) == 0


class TestSORTTracker:
    def test_assigns_stable_id_across_frames(self):
        tracker = SORTTracker(min_hits=2, max_age=5)
        ids = []
        for f in range(6):
            tracked = tracker.update([_det(100 + f * 3, 100)])
            if tracked:
                ids.append(tracked[0]["id"])

        assert ids, "tracker never reported a confirmed track"
        assert len(set(ids)) == 1, f"track ID changed across frames: {ids}"

    def test_two_objects_get_distinct_ids(self):
        tracker = SORTTracker(min_hits=1)
        for f in range(4):
            tracked = tracker.update([_det(50 + f * 2, 50), _det(400 + f * 2, 300)])

        assert len({t["id"] for t in tracked}) == 2

    def test_detections_are_not_applied_to_the_wrong_track(self):
        """Regression: index misalignment used to cross-assign detections.

        Two well-separated objects must keep their own labels and distances.
        """
        tracker = SORTTracker(min_hits=1)
        for f in range(6):
            tracked = tracker.update([
                _det(40 + f, 40, label="STOP SIGN", distance=300.0),
                _det(400 + f, 300, label="PEDESTRIAN", distance=800.0),
            ])

        by_label = {t["label"]: t for t in tracked}
        assert set(by_label) == {"STOP SIGN", "PEDESTRIAN"}
        assert by_label["STOP SIGN"]["distance"] == pytest.approx(300.0)
        assert by_label["PEDESTRIAN"]["distance"] == pytest.approx(800.0)

    def test_track_is_retired_after_max_age(self):
        tracker = SORTTracker(min_hits=1, max_age=3)
        for f in range(4):
            tracker.update([_det(100 + f, 100)])

        for _ in range(10):
            tracked = tracker.update([])

        assert tracked == []
        assert tracker.trackers == []

    def test_track_survives_a_brief_detection_gap(self):
        tracker = SORTTracker(min_hits=1, max_age=5)
        for f in range(4):
            first = tracker.update([_det(100 + f * 2, 100)])
        original_id = first[0]["id"]

        tracker.update([])  # detector misses one frame
        tracked = tracker.update([_det(112, 100)])

        assert any(t["id"] == original_id for t in tracked)

    def test_coasting_flag_set_when_detection_missing(self):
        tracker = SORTTracker(min_hits=1, max_age=5)
        for f in range(3):
            tracker.update([_det(100 + f, 100)])

        tracked = tracker.update([])
        assert tracked and tracked[0]["coasting"] is True

    def test_empty_update_on_empty_tracker_is_safe(self):
        assert SORTTracker().update([]) == []
        assert SORTTracker().update(None) == []

    def test_speed_is_estimated_for_closing_object(self):
        tracker = SORTTracker(min_hits=1, fps=30.0)
        distance = 900.0
        for f in range(8):
            tracked = tracker.update([_det(100 + f, 100, distance=distance)])
            distance -= 20.0  # 20cm/frame @30fps = 600cm/s = 21.6 km/h

        assert tracked[0]["closing"] is True
        assert tracked[0]["speed_kmh"] == pytest.approx(21.6, abs=1.0)

    def test_state_stays_finite_over_a_long_run(self):
        tracker = SORTTracker(min_hits=1)
        for f in range(200):
            tracked = tracker.update([_det(50 + (f % 100), 50 + (f % 40))])

        assert tracked
        assert all(np.isfinite(v) for v in tracked[0]["bbox"])
