import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import cv2
import numpy as np
import ctypes
from ultralytics import YOLO
from config.settings import CAMERA_SOURCE

def secure_ram():
    if os.name != 'posix':
        return
    try:
        libc = ctypes.CDLL("libc.so.6")
        libc.prctl(4, 0, 0, 0, 0)
    except Exception:
        pass

def load_model():
    onnx_path = 'yolov8n-pose.onnx'
    pt_path   = 'yolov8n-pose.pt'
    if os.path.exists(onnx_path):
        print("[MODEL] Loading optimized ONNX model.")
        return YOLO(onnx_path, task='pose')
    print("[MODEL] Loading standard .pt model.")
    return YOLO(pt_path)

def check_lens_tamper(results, frame_buf):
    no_humans  = (results is None or results[0].keypoints is None or
                  len(results[0].keypoints.data) == 0)
    has_motion = float(np.std(frame_buf)) > 8.0
    return no_humans and has_motion

class EphemeralExtractor:
    def __init__(self):
        secure_ram()
        self.model     = load_model()
        self.frame_buf = np.zeros((480, 640, 3), dtype=np.uint8)

    def process_stream(self, intent_engine, kafka_egress):
        cap = cv2.VideoCapture(CAMERA_SOURCE)
        if not cap.isOpened():
            print("[WARN] Camera 0 failed, trying camera 1...")
            cap = cv2.VideoCapture(1)

        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        cap.set(cv2.CAP_PROP_FPS, 30)

        if not cap.isOpened():
            print("[ERROR] Cannot open any camera.")
            return

        print("[STREAM] Camera armed. Processing frames...")

        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            frame = cv2.resize(frame, (640, 480))
            np.copyto(self.frame_buf, frame)

            results = self.model(self.frame_buf, verbose=False, imgsz=320)
            self.frame_buf.fill(0)

            if check_lens_tamper(results, self.frame_buf):
                kafka_egress.fire_alert("Aisle_4_Camera",
                                        event_type="LENS_TAMPER",
                                        confidence=100.0)
                continue

            keypoints = None
            if results and results[0].keypoints is not None:
                kp_data = results[0].keypoints.data
                if kp_data is not None and len(kp_data) > 0:
                    keypoints = kp_data.cpu().numpy()

            if keypoints is not None and len(keypoints) > 0:
                event_type, confidence = intent_engine.evaluate(keypoints[0])
                if event_type is not None:
                    kafka_egress.fire_alert("Aisle_4_Camera",
                                            event_type=event_type,
                                            confidence=confidence)

        cap.release()
