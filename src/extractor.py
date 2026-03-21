import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import cv2
import numpy as np
import ctypes
from ultralytics import YOLO
from config.settings import CAMERA_SOURCE

KNOWN_SIGN_WIDTH_CM = 60.0
FOCAL_LENGTH = 700.0

def secure_ram():
    if os.name != 'posix':
        return
    try:
        libc = ctypes.CDLL("libc.so.6")
        libc.prctl(4, 0, 0, 0, 0)
    except Exception:
        pass

def estimate_distance(bbox_width_px):
    if bbox_width_px <= 0:
        return None
    distance = (KNOWN_SIGN_WIDTH_CM * FOCAL_LENGTH) / bbox_width_px
    return round(distance, 1)

def load_model():
    print("[MODEL] Loading YOLOv8 traffic sign detection model...")
    return YOLO('yolov8n.pt')

class EphemeralExtractor:
    def __init__(self):
        secure_ram()
        self.model     = load_model()
        self.frame_buf = np.zeros((480, 640, 3), dtype=np.uint8)

    def process_stream(self, intent_engine, kafka_egress):
        cap = cv2.VideoCapture(CAMERA_SOURCE)
        if not cap.isOpened():
            cap = cv2.VideoCapture(1)

        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        cap.set(cv2.CAP_PROP_FPS, 30)

        if not cap.isOpened():
            print("[ERROR] Cannot open camera.")
            return

        print("[STREAM] Camera armed. Scanning for traffic signs...")

        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            frame = cv2.resize(frame, (640, 480))
            np.copyto(self.frame_buf, frame)

            results = self.model(self.frame_buf, verbose=False, imgsz=320)
            self.frame_buf.fill(0)

            if results and results[0].boxes is not None:
                boxes = results[0].boxes
                for box in boxes:
                    cls_id     = int(box.cls[0])
                    conf       = float(box.conf[0])
                    label      = self.model.names[cls_id]
                    bbox_width = float(box.xywh[0][2])
                    distance   = estimate_distance(bbox_width)

                    detection = {
                        'label':    label,
                        'conf':     round(conf * 100, 1),
                        'distance': distance
                    }

                    alert = intent_engine.evaluate(detection)
                    if alert:
                        kafka_egress.fire_alert(
                            "Road_Camera_1",
                            event_type=label.upper(),
                            confidence=detection['conf'],
                            distance=distance
                        )

        cap.release()