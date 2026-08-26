"""Runs the pipeline on a real video source and serves annotated frames.

This is what replaces the dashboard's hand-drawn road animation. A background
thread pulls frames from a file, RTSP URL or camera, runs them through the same
detect -> track -> Kalman -> alert path as the edge node, and publishes:

  * the latest annotated frame as JPEG bytes, for the MJPEG endpoint
  * each alert, signed and verified, to a callback (the dashboard's socket emit)

Frames are held only as the current JPEG for streaming; nothing is written to
disk and no history is kept.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

import cv2

from config import settings
from src.intent_engine import IntentEngine
from src.kafka_egress import build_payload, verify_tamper_proof
from src.logging_config import get_logger

log = get_logger(__name__)


class VideoWorker:
    """Processes a video source in the background and exposes annotated frames."""

    def __init__(
        self,
        source: Any,
        on_alert: Callable[[dict], None] | None = None,
        loop: bool = True,
        target_fps: float | None = None,
        model_path: str | None = None,
        camera_id: str = "Road_Camera_1",
        jpeg_quality: int = 80,
    ) -> None:
        self.source = source
        self.on_alert = on_alert
        self.loop = loop
        self.model_path = model_path or settings.MODEL_PATH
        self.camera_id = camera_id
        self.jpeg_quality = jpeg_quality

        self._frame_jpeg: bytes | None = None
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._running = False

        self.source_fps = 30.0
        self.target_fps = target_fps
        self.stats = {
            "frames": 0,
            "alerts": 0,
            "tracks_active": 0,
            "fps": 0.0,
            "loops": 0,
        }

    # --- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        if self._thread is not None:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

    # --- frame access ------------------------------------------------------

    def latest_jpeg(self) -> bytes | None:
        with self._lock:
            return self._frame_jpeg

    def mjpeg_stream(self):
        """Yield a multipart MJPEG stream of the latest annotated frames."""
        boundary = b"--frame\r\n"
        while True:
            frame = self.latest_jpeg()
            if frame is None:
                time.sleep(0.05)
                continue
            yield boundary + b"Content-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"
            # Cap the stream rate; the worker may run faster or slower.
            time.sleep(1.0 / max(1.0, self.target_fps or self.source_fps))

    # --- worker ------------------------------------------------------------

    def _emit(self, alert) -> None:
        """Sign an alert exactly as the egress would, verify it, and hand it on."""
        payload = build_payload(
            camera_id=self.camera_id,
            event_type=alert.event_type,
            confidence=alert.confidence,
            secret_key=settings.ZK_SECRET_KEY,
            distance=alert.distance,
            ttc=alert.ttc,
            breached=alert.breached,
            severity=alert.severity,
            speed_kmh=alert.speed_kmh,
            track_id=alert.track_id,
        )
        payload["verified"] = verify_tamper_proof(
            payload["location"], payload["timestamp"],
            payload["zk_proof"], settings.ZK_SECRET_KEY,
        )
        self.stats["alerts"] += 1
        if self.on_alert is not None:
            self.on_alert(payload)

    def _open(self) -> cv2.VideoCapture | None:
        cap = cv2.VideoCapture(self.source)
        if not cap.isOpened():
            log.error("VideoWorker could not open source %r", self.source)
            return None
        self.source_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        if self.target_fps is None:
            self.target_fps = self.source_fps
        return cap

    def _run(self) -> None:
        # Imported here so the dashboard still starts without torch installed.
        from src.extractor import EphemeralExtractor

        cap = self._open()
        if cap is None:
            return

        extractor = EphemeralExtractor(
            camera_source=self.source, model_path=self.model_path
        )
        intent_engine = IntentEngine(fps=self.source_fps)
        encode_params = [int(cv2.IMWRITE_JPEG_QUALITY), self.jpeg_quality]

        log.info("VideoWorker running on %r (%.1f fps)", self.source, self.source_fps)
        started = time.perf_counter()
        frame_interval = 1.0 / max(1.0, self.target_fps or self.source_fps)

        try:
            while self._running:
                tick = time.perf_counter()
                ret, frame = cap.read()

                if not ret:
                    if self.loop:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        self.stats["loops"] += 1
                        # Track IDs and filters refer to objects that are gone.
                        intent_engine = IntentEngine(fps=self.source_fps)
                        continue
                    break

                frame = cv2.resize(frame, (settings.FRAME_WIDTH, settings.FRAME_HEIGHT))
                tracked, alerts = extractor.process_frame(frame, intent_engine)

                for alert in alerts:
                    self._emit(alert)

                elapsed = time.perf_counter() - started
                if elapsed > 0:
                    extractor.measured_fps = extractor.frames_processed / elapsed

                annotated = extractor.annotate(frame, tracked, alerts)
                ok, buf = cv2.imencode(".jpg", annotated, encode_params)
                if ok:
                    with self._lock:
                        self._frame_jpeg = buf.tobytes()

                self.stats["frames"] = extractor.frames_processed
                self.stats["tracks_active"] = len(tracked)
                self.stats["fps"] = round(extractor.measured_fps, 1)

                # Pace playback to roughly real time.
                lag = frame_interval - (time.perf_counter() - tick)
                if lag > 0:
                    time.sleep(lag)
        except Exception as exc:  # pragma: no cover - background thread
            log.exception("VideoWorker stopped: %s", exc)
        finally:
            cap.release()
            log.info("VideoWorker finished after %d frames", self.stats["frames"])
