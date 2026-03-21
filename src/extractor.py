import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import cv2
import numpy as np
import ctypes
from ultralytics import YOLO
from config.settings import CAMERA_SOURCE

KNOWN_SIGN_WIDTH_CM = 60.0
FOCAL_LENGTH_PX     = 700.0

CRITICAL_SIGNS = [
    'stop sign', 'speed limit', 'no entry', 'traffic light',
    'yield', 'warning', 'pedestrian', 'school zone', 'sign'
]

def secure_ram():
    if os.name != 'posix':
        return
    try:
        libc = ctypes.CDLL("libc.so.6")
        libc.prctl(4, 0, 0, 0, 0)
    except Exception:
        pass

def estimate_distance_cm(bbox_width_px):
    if bbox_width_px <= 0:
        return None
    return round((KNOWN_SIGN_WIDTH_CM * FOCAL_LENGTH_PX) / bbox_width_px, 1)

def load_model():
    print("[MODEL] Loading YOLOv8n for traffic sign detection...")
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
                for box in results[0].boxes:
                    cls_id     = int(box.cls[0])
                    conf       = float(box.conf[0])
                    label      = self.model.names[cls_id].lower()
                    bbox_w     = float(box.xywh[0][2])
                    distance   = estimate_distance_cm(bbox_w)

                    is_sign = any(s in label for s in CRITICAL_SIGNS)
                    if not is_sign or conf < 0.35:
                        continue

                    detection = {
                        'label':    label,
                        'conf':     round(conf * 100, 1),
                        'distance': distance,
                        'bbox_w':   bbox_w
                    }

                    result = intent_engine.evaluate(detection)
                    if result:
                        kafka_egress.fire_alert(
                            camera_id  = "Road_Camera_1",
                            event_type = result['event_type'],
                            confidence = result['confidence'],
                            distance   = result['distance'],
                            ttc        = result.get('ttc'),
                            breached   = result.get('breached', False)
                        )

        cap.release()