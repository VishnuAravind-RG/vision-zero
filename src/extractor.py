"""Camera ingest, detection and tracking -- the edge half of the pipeline.

Frames are read, run through YOLO, converted into tracked detections, and then
discarded. The frame buffer is zeroed after every inference so that raw video
does not linger in process memory longer than it takes to analyse it.
"""

from __future__ import annotations

import ctypes
import os
import time
from typing import Any

import cv2
import numpy as np

from config.settings import (
    CAMERA_SOURCE,
    CRITICAL_DISTANCE_CM,
    DANGER_DISTANCE_CM,
    DETECTION_CONFIDENCE,
    EGO_PATH_ENABLED,
    EGO_PATH_FAR_FRAC,
    EGO_PATH_NEAR_FRAC,
    FOCAL_LENGTH_PX,
    FPS,
    FRAME_HEIGHT,
    FRAME_WIDTH,
    INFERENCE_SIZE,
    MAX_BBOX_WIDTH_FRAC,
    MODEL_PATH,
    SHOW_WINDOW,
    TRACK_IOU_THRESHOLD,
    TRACK_MAX_AGE,
    TRACK_MIN_HITS,
    WRONG_WAY_COOLDOWN_FRAMES,
    WRONG_WAY_ENABLED,
    WRONG_WAY_FLOW_THRESHOLD,
)
from src.geometry import (
    canonical_label,
    ego_path_half_width,
    estimate_distance_cm,
    in_ego_path,
    is_plausible_bbox,
)
from src.logging_config import get_logger
from src.sort_tracker import SORTTracker

log = get_logger(__name__)

# Height of the HUD strip drawn along the top of every annotated frame.
_STATUS_STRIP_H = 26


def secure_ram() -> None:
    """Ask the kernel not to dump this process's memory to disk.

    Best-effort and Linux-only; a core dump of a process holding video frames
    would defeat the point of wiping them.
    """
    if os.name != "posix":
        return
    try:
        libc = ctypes.CDLL("libc.so.6")
        libc.prctl(4, 0, 0, 0, 0)  # PR_SET_DUMPABLE = 4, 0 = not dumpable
        log.debug("Core dumps disabled for this process")
    except Exception as exc:
        log.debug("Could not disable core dumps: %s", exc)


def wipe_frame(frame_buf: np.ndarray) -> None:
    """Zero a frame buffer in place."""
    frame_buf.fill(0)


class OpticalFlowWrongWay:
    """Flags dominant upward optical flow, which reads as oncoming motion."""

    def __init__(self, threshold: float = WRONG_WAY_FLOW_THRESHOLD) -> None:
        self.prev_gray: np.ndarray | None = None
        self.threshold = threshold
        self.lk_params = {
            "winSize": (15, 15),
            "maxLevel": 2,
            "criteria": (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 10, 0.03),
        }
        self.feature_params = {
            "maxCorners": 60, "qualityLevel": 0.3, "minDistance": 7, "blockSize": 7,
        }

    def check(self, gray_frame: np.ndarray) -> bool:
        prev, self.prev_gray = self.prev_gray, gray_frame.copy()
        if prev is None:
            return False

        p0 = cv2.goodFeaturesToTrack(prev, mask=None, **self.feature_params)
        if p0 is None or len(p0) < 5:
            return False

        p1, status, _ = cv2.calcOpticalFlowPyrLK(prev, gray_frame, p0, None, **self.lk_params)
        if p1 is None or status is None:
            return False

        good_new = p1[status.flatten() == 1]
        good_old = p0[status.flatten() == 1]
        if len(good_new) == 0:
            return False

        mean_dy = float(np.mean(good_new[:, 1] - good_old[:, 1]))
        return mean_dy < -self.threshold


class EphemeralExtractor:
    """Reads frames, detects and tracks signs, and hands alerts to the egress."""

    def __init__(self, camera_source: Any = CAMERA_SOURCE, model_path: str = MODEL_PATH) -> None:
        secure_ram()
        self.camera_source = camera_source
        self.model = self._load_model(model_path)
        self.frame_buf = np.zeros((FRAME_HEIGHT, FRAME_WIDTH, 3), dtype=np.uint8)
        self.flow = OpticalFlowWrongWay()
        self.tracker = SORTTracker(
            max_age=TRACK_MAX_AGE,
            min_hits=TRACK_MIN_HITS,
            iou_threshold=TRACK_IOU_THRESHOLD,
            fps=FPS,
        )
        self.frames_processed = 0
        self.measured_fps = 0.0
        self._running = False
        self._wrong_way_cooldown = 0
        self._seen_ids: set[int] = set()

    @staticmethod
    def _load_model(model_path: str):
        from ultralytics import YOLO

        log.info("Loading model %s", model_path)
        return YOLO(model_path)

    def _open_capture(self) -> cv2.VideoCapture | None:
        cap = cv2.VideoCapture(self.camera_source)
        if not cap.isOpened() and isinstance(self.camera_source, int):
            log.warning("Camera %s unavailable, trying index 1", self.camera_source)
            cap = cv2.VideoCapture(1)

        if not cap.isOpened():
            log.error("Cannot open camera source %r", self.camera_source)
            return None

        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_WIDTH)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)
        cap.set(cv2.CAP_PROP_FPS, FPS)
        return cap

    def detect(self, frame: np.ndarray) -> list[dict[str, Any]]:
        """Run detection on a frame and return driver-relevant detections."""
        results = self.model(frame, verbose=False, imgsz=INFERENCE_SIZE)
        detections: list[dict[str, Any]] = []

        if not results or results[0].boxes is None:
            return detections

        for box in results[0].boxes:
            conf = float(box.conf[0])
            if conf < DETECTION_CONFIDENCE:
                continue

            raw_label = self.model.names[int(box.cls[0])]
            label = canonical_label(raw_label)
            if label is None:
                continue

            xyxy = box.xyxy[0].cpu().numpy()
            bbox_w = float(xyxy[2] - xyxy[0])

            if not is_plausible_bbox(bbox_w, FRAME_WIDTH, MAX_BBOX_WIDTH_FRAC):
                continue

            detections.append({
                "x1": float(xyxy[0]), "y1": float(xyxy[1]),
                "x2": float(xyxy[2]), "y2": float(xyxy[3]),
                "label": label,
                # Kept on a 0-100 scale to match the intent engine's threshold.
                "conf": round(conf * 100, 1),
                "distance": estimate_distance_cm(bbox_w, label, FOCAL_LENGTH_PX),
            })

        return detections

    def _handle_wrong_way(self, gray: np.ndarray, kafka_egress) -> None:
        if not WRONG_WAY_ENABLED:
            return

        if self._wrong_way_cooldown > 0:
            self._wrong_way_cooldown -= 1
            return

        if not self.flow.check(gray):
            return

        # Without a cooldown this fired on every frame of a sustained motion,
        # flooding the topic with hundreds of identical alerts.
        self._wrong_way_cooldown = WRONG_WAY_COOLDOWN_FRAMES
        log.warning("Wrong-way motion detected")
        kafka_egress.fire_alert(
            camera_id="Road_Camera_1",
            event_type="WRONG_WAY",
            confidence=95.0,
            breached=True,
            severity="CRITICAL",
        )

    # Severity colours in BGR.
    _COLOUR_OK = (120, 220, 120)
    _COLOUR_WARN = (60, 180, 250)
    _COLOUR_CRIT = (60, 60, 240)
    _COLOUR_COAST = (180, 180, 180)

    _COLOUR_OFFPATH = (110, 110, 110)

    def _track_colour(self, trk: dict[str, Any]) -> tuple[int, int, int]:
        # Objects outside the ego corridor are monitored but not warned about,
        # so they are drawn muted.
        if not trk.get("in_path", True):
            return self._COLOUR_OFFPATH
        if trk["coasting"]:
            return self._COLOUR_COAST
        dist = trk["distance"]
        if dist is None:
            return self._COLOUR_OK
        if dist < CRITICAL_DISTANCE_CM:
            return self._COLOUR_CRIT
        if dist < DANGER_DISTANCE_CM:
            return self._COLOUR_WARN
        return self._COLOUR_OK

    def _draw_ego_corridor(self, overlay: np.ndarray) -> None:
        h, w = overlay.shape[:2]
        top_half = ego_path_half_width(0, w, h, EGO_PATH_NEAR_FRAC, EGO_PATH_FAR_FRAC)
        bot_half = ego_path_half_width(h, w, h, EGO_PATH_NEAR_FRAC, EGO_PATH_FAR_FRAC)
        cx = w / 2.0

        corridor = np.array([
            [int(cx - top_half), 0], [int(cx + top_half), 0],
            [int(cx + bot_half), h], [int(cx - bot_half), h],
        ], dtype=np.int32)

        shade = overlay.copy()
        cv2.fillPoly(shade, [corridor], (70, 130, 70))
        cv2.addWeighted(shade, 0.20, overlay, 0.80, 0, overlay)
        # Draw only the two side rails; closing the polygon would paint a line
        # across the top and bottom edges of the frame.
        for a, b in ((0, 3), (1, 2)):
            cv2.line(overlay, tuple(corridor[a]), tuple(corridor[b]),
                     (120, 200, 120), 1, cv2.LINE_AA)
        cv2.putText(overlay, "EGO PATH", (int(cx) - 30, h - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.36, (120, 200, 120), 1, cv2.LINE_AA)

    def annotate(self, frame: np.ndarray, tracked: list[dict[str, Any]],
                 alerts: list[Any] | None = None) -> np.ndarray:
        """Draw the ADAS overlay: ego corridor, track boxes, distance and HUD."""
        overlay = frame.copy()

        if EGO_PATH_ENABLED:
            self._draw_ego_corridor(overlay)

        for trk in tracked:
            x1, y1, x2, y2 = (int(v) for v in trk["bbox"])
            colour = self._track_colour(trk)
            in_path = trk.get("in_path", True)
            thickness = 1 if (trk["coasting"] or not in_path) else 2
            cv2.rectangle(overlay, (x1, y1), (x2, y2), colour, thickness)

            if in_path:
                # Corner ticks mark the targets that can actually raise a warning.
                tick = max(6, min(18, (x2 - x1) // 5))
                for cx, cy, dx, dy in ((x1, y1, 1, 1), (x2, y1, -1, 1),
                                       (x1, y2, 1, -1), (x2, y2, -1, -1)):
                    cv2.line(overlay, (cx, cy), (cx + dx * tick, cy), colour, 2)
                    cv2.line(overlay, (cx, cy), (cx, cy + dy * tick), colour, 2)

            caption = f"#{trk['id']} {trk['label']}"
            if trk["distance"] is not None:
                caption += f"  {trk['distance'] / 100:.1f}m"
            if in_path and trk["speed_kmh"]:
                caption += f"  {trk['speed_kmh']:.0f}km/h"
            if trk["coasting"]:
                caption += "  (predicted)"

            scale = 0.45 if in_path else 0.35
            (tw, th), _ = cv2.getTextSize(caption, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
            frame_h, frame_w = overlay.shape[:2]
            # Keep the label inside the frame and clear of the status strip.
            ty = max(_STATUS_STRIP_H + th + 2, y1 - 4)
            ty = min(ty, frame_h - 2)
            tx = min(max(0, x1), max(0, frame_w - tw - 8))
            if in_path:
                cv2.rectangle(overlay, (tx, ty - th - 4), (tx + tw + 6, ty + 3), colour, -1)
                text_colour = (20, 20, 20)
            else:
                text_colour = colour
            cv2.putText(overlay, caption, (tx + 3, ty),
                        cv2.FONT_HERSHEY_SIMPLEX, scale, text_colour, 1, cv2.LINE_AA)

        h, w = overlay.shape[:2]
        in_path_count = sum(1 for t in tracked if t.get("in_path", True))

        # Status strip along the top.
        cv2.rectangle(overlay, (0, 0), (w, _STATUS_STRIP_H), (18, 18, 24), -1)
        cv2.putText(overlay, "VISION-ZERO ADAS", (8, 18),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (230, 230, 230), 1, cv2.LINE_AA)
        hud = (f"tracked {len(tracked)}   in-path {in_path_count}   "
               f"{self.measured_fps:.1f} FPS   frame {self.frames_processed}")
        (tw, _), _ = cv2.getTextSize(hud, cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1)
        cv2.putText(overlay, hud, (w - tw - 8, 18),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, (170, 170, 170), 1, cv2.LINE_AA)

        # Alert banner along the bottom when something fired this frame.
        if alerts:
            worst = max(alerts, key=lambda a: a.severity == "CRITICAL")
            colour = self._COLOUR_CRIT if worst.severity == "CRITICAL" else self._COLOUR_WARN
            banner = f"{worst.severity}: {worst.event_type} #{worst.track_id}"
            if worst.ttc is not None:
                banner += f"   TTC {worst.ttc:.1f}s"
            banner += f"   {worst.distance / 100:.1f}m"
            cv2.rectangle(overlay, (0, h - 30), (w, h), colour, -1)
            cv2.putText(overlay, banner, (10, h - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2, cv2.LINE_AA)

        return overlay

    def stop(self) -> None:
        self._running = False

    def process_frame(self, frame: np.ndarray, intent_engine,
                      kafka_egress=None) -> tuple[list[dict[str, Any]], list[Any]]:
        """Run one frame through the full pipeline.

        Returns `(tracked_objects, alerts)`. Shared by the live camera loop and
        the offline video runner so both exercise identical logic.
        """
        np.copyto(self.frame_buf, frame)

        if kafka_egress is not None:
            gray = cv2.cvtColor(self.frame_buf, cv2.COLOR_BGR2GRAY)
            self._handle_wrong_way(gray, kafka_egress)

        detections = self.detect(self.frame_buf)

        # The raw frame has been reduced to coordinates; destroy it.
        wipe_frame(self.frame_buf)

        tracked = self.tracker.update(detections)

        alerts = []
        for trk in tracked:
            self._seen_ids.add(trk["id"])

            trk["in_path"] = (
                in_ego_path(
                    trk["bbox"], FRAME_WIDTH, FRAME_HEIGHT,
                    EGO_PATH_NEAR_FRAC, EGO_PATH_FAR_FRAC,
                )
                if EGO_PATH_ENABLED else True
            )

            alert = intent_engine.evaluate({
                "label": trk["label"],
                # Confidence was hardcoded to 80.0 here previously,
                # discarding the detector's actual score.
                "conf": self._confidence_for(trk, detections),
                "distance": trk["distance"],
                "track_id": trk["id"],
                "speed_kmh": trk["speed_kmh"],
                "in_path": trk["in_path"],
            })
            # Display the Kalman-smoothed closing speed rather than the
            # tracker's raw frame-to-frame estimate.
            smoothed_speed = intent_engine.speed_for(trk["id"])
            if smoothed_speed:
                trk["speed_kmh"] = smoothed_speed

            if alert is not None:
                alerts.append(alert)

        # Release per-track state for tracks that have left the scene.
        live_ids = {t["id"] for t in tracked}
        for gone in self._seen_ids - live_ids:
            intent_engine.forget(gone)
        self._seen_ids = live_ids

        self.frames_processed += 1
        return tracked, alerts

    @staticmethod
    def publish(kafka_egress, alert, camera_id: str = "Road_Camera_1") -> None:
        kafka_egress.fire_alert(
            camera_id=camera_id,
            event_type=alert.event_type,
            confidence=alert.confidence,
            distance=alert.distance,
            ttc=alert.ttc,
            breached=alert.breached,
            severity=alert.severity,
            speed_kmh=alert.speed_kmh,
            track_id=alert.track_id,
        )

    def process_stream(self, intent_engine, kafka_egress) -> None:
        """Main loop: capture -> detect -> track -> evaluate -> publish."""
        cap = self._open_capture()
        if cap is None:
            return

        log.info("Camera armed. SORT tracker active.")
        self._running = True
        started = time.perf_counter()

        try:
            while self._running and cap.isOpened():
                ret, frame = cap.read()
                if not ret:
                    log.info("Stream ended")
                    break

                frame = cv2.resize(frame, (FRAME_WIDTH, FRAME_HEIGHT))
                tracked, alerts = self.process_frame(frame, intent_engine, kafka_egress)

                for alert in alerts:
                    self.publish(kafka_egress, alert)

                elapsed = time.perf_counter() - started
                if elapsed > 0:
                    self.measured_fps = self.frames_processed / elapsed

                if SHOW_WINDOW:
                    cv2.imshow("VISION-ZERO", self.annotate(frame, tracked))
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break

                if self.frames_processed % 300 == 0:
                    log.info(
                        "%d frames | %.1f FPS | %d active tracks",
                        self.frames_processed, self.measured_fps, len(tracked),
                    )
        finally:
            cap.release()
            if SHOW_WINDOW:
                cv2.destroyAllWindows()
            wipe_frame(self.frame_buf)
            log.info(
                "Pipeline stopped after %d frames (%.1f FPS average)",
                self.frames_processed, self.measured_fps,
            )

    @staticmethod
    def _confidence_for(trk: dict[str, Any], detections: list[dict[str, Any]]) -> float:
        """Recover the detector confidence for a track from this frame's detections.

        A coasting track has no detection this frame, so fall back to a
        neutral-but-passing score rather than dropping the track's alert.
        """
        best = 0.0
        for det in detections:
            if det["label"] == trk["label"]:
                best = max(best, det["conf"])
        return best if best > 0 else 60.0
