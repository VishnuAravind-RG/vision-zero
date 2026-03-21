import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import cv2
import numpy as np
import ctypes
from ultralytics import YOLO
from config.settings import CAMERA_SOURCE
from src.sort_tracker import SORTTracker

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

def memset_frame(frame_buf):
    try:
        libc = ctypes.CDLL("libc.so.6")
        libc.memset(
            frame_buf.ctypes.data_as(ctypes.c_void_p),
            0,
            ctypes.c_size_t(frame_buf.nbytes)
        )
    except Exception:
        frame_buf.fill(0)

def estimate_distance_cm(bbox_width_px):
    if bbox_width_px <= 0:
        return None
    return round((KNOWN_SIGN_WIDTH_CM * FOCAL_LENGTH_PX) / bbox_width_px, 1)

class OpticalFlowWrongWay:
    def __init__(self):
        self.prev_gray = None
        self.lk_params = dict(
            winSize=(15,15), maxLevel=2,
            criteria=(cv2.TERM_CRITERIA_EPS|cv2.TERM_CRITERIA_COUNT, 10, 0.03)
        )
        self.feature_params = dict(
            maxCorners=60, qualityLevel=0.3, minDistance=7, blockSize=7
        )

    def check(self, gray_frame):
        if self.prev_gray is None:
            self.prev_gray = gray_frame.copy()
            return False
        p0 = cv2.goodFeaturesToTrack(self.prev_gray, mask=None, **self.feature_params)
        if p0 is None or len(p0) < 5:
            self.prev_gray = gray_frame.copy()
            return False
        p1, st, _ = cv2.calcOpticalFlowPyrLK(
            self.prev_gray, gray_frame, p0, None, **self.lk_params
        )
        if p1 is None:
            self.prev_gray = gray_frame.copy()
            return False
        good_new = p1[st==1]
        good_old = p0[st==1]
        if len(good_new) == 0:
            self.prev_gray = gray_frame.copy()
            return False
        dy = good_new[:,1] - good_old[:,1]
        self.prev_gray = gray_frame.copy()
        return float(np.mean(dy)) < -3.0

def load_model():
    print("[MODEL] Loading YOLOv8n...")
    return YOLO('yolov8n.pt')

class EphemeralExtractor:
    def __init__(self):
        secure_ram()
        self.model     = load_model()
        self.frame_buf = np.zeros((480,640,3), dtype=np.uint8)
        self.flow      = OpticalFlowWrongWay()
        self.tracker   = SORTTracker(max_age=5, min_hits=2, iou_threshold=0.3)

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
        print("[STREAM] Camera armed. SORT tracker active.")
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break
            frame = cv2.resize(frame, (640,480))
            np.copyto(self.frame_buf, frame)
            gray = cv2.cvtColor(self.frame_buf, cv2.COLOR_BGR2GRAY)
            if self.flow.check(gray):
                print("[OPTICAL FLOW] WRONG WAY DETECTED")
                kafka_egress.fire_alert(
                    "Road_Camera_1","WRONG_WAY",
                    95.0,None,None,True,"fleet_hr_topic"
                )
            results = self.model(self.frame_buf, verbose=False, imgsz=320)
            memset_frame(self.frame_buf)

            detections = []
            if results and results[0].boxes is not None:
                for box in results[0].boxes:
                    cls_id  = int(box.cls[0])
                    conf    = float(box.conf[0])
                    label   = self.model.names[cls_id].lower()
                    xyxy    = box.xyxy[0].cpu().numpy()
                    bbox_w  = float(box.xywh[0][2])
                    dist    = estimate_distance_cm(bbox_w)
                    if not any(s in label for s in CRITICAL_SIGNS) or conf < 0.35:
                        continue
                    detections.append({
                        'x1': float(xyxy[0]), 'y1': float(xyxy[1]),
                        'x2': float(xyxy[2]), 'y2': float(xyxy[3]),
                        'label': label, 'conf': round(conf*100,1),
                        'distance': dist
                    })

            tracked = self.tracker.update(detections)

            for trk in tracked:
                detection = {
                    'label':    trk['label'],
                    'conf':     80.0,
                    'distance': trk['distance'],
                    'bbox_w':   trk['bbox'][2] - trk['bbox'][0],
                    'track_id': trk['id'],
                    'speed_kmh':trk['speed_kmh']
                }
                result = intent_engine.evaluate(detection)
                if result:
                    result['track_id']  = trk['id']
                    result['speed_kmh'] = trk['speed_kmh']
                    topic = "fleet_hr_topic" if result.get('breached') else "maps_api_topic"
                    kafka_egress.fire_alert(
                        f"Road_Camera_1",
                        result['event_type'],
                        result['confidence'],
                        result['distance'],
                        result.get('ttc'),
                        result.get('breached', False),
                        topic,
                        result.get('severity','WARNING'),
                        trk['speed_kmh'],
                        trk['id']
                    )
        cap.release()