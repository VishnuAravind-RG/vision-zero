import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import numpy as np
from collections import deque
from filterpy.kalman import KalmanFilter

DANGER_DISTANCE_CM = 300.0
DANGER_TTC_SEC     = 2.0
COOLDOWN_FRAMES    = 30
CONF_THRESHOLD     = 35.0
FPS                = 30.0

CRITICAL_SIGNS = [
    'stop sign', 'speed limit', 'no entry', 'traffic light',
    'yield', 'warning', 'pedestrian', 'school zone', 'sign'
]

class KalmanDistanceFilter:
    def __init__(self):
        self.kf = KalmanFilter(dim_x=2, dim_z=1)
        self.kf.F = np.array([[1, 1], [0, 1]])
        self.kf.H = np.array([[1, 0]])
        self.kf.P *= 1000
        self.kf.R  = np.array([[50]])
        self.kf.Q  = np.array([[1, 0], [0, 1]])
        self.initialized = False

    def update(self, raw_distance):
        if not self.initialized:
            self.kf.x = np.array([[raw_distance], [0]])
            self.initialized = True
        self.kf.predict()
        self.kf.update(np.array([[raw_distance]]))
        smoothed   = float(self.kf.x[0])
        velocity   = float(self.kf.x[1])
        return smoothed, velocity

class IntentEngine:
    def __init__(self):
        self.filters  = {}
        self.cooldown = {}
        self.sample_window = deque(maxlen=60)
        self.sample_count  = 0

    def _get_filter(self, label):
        if label not in self.filters:
            self.filters[label]  = KalmanDistanceFilter()
            self.cooldown[label] = 0
        return self.filters[label]

    def evaluate(self, detection):
        label    = detection['label']
        conf     = detection['conf']
        distance = detection['distance']

        self.sample_window.append(label)
        self.sample_count += 1

        if conf < CONF_THRESHOLD or distance is None:
            return None

        cd = self.cooldown.get(label, 0)
        if cd > 0:
            self.cooldown[label] = cd - 1
            return None

        kf = self._get_filter(label)
        smoothed, velocity = kf.update(distance)

        ttc = None
        if velocity < -0.5:
            ttc = round(abs(smoothed / (velocity * FPS)), 2)

        is_critical  = any(s in label for s in CRITICAL_SIGNS)
        dist_breach  = smoothed < DANGER_DISTANCE_CM
        ttc_breach   = ttc is not None and ttc < DANGER_TTC_SEC

        if is_critical and (dist_breach or ttc_breach):
            self.cooldown[label] = COOLDOWN_FRAMES
            confidence = min(99.0, conf + (1 - smoothed / DANGER_DISTANCE_CM) * 20)
            print(f"[INTENT] {label.upper()} | dist={smoothed:.0f}cm | TTC={ttc}s | conf={confidence:.1f}%")
            return {
                'event_type': label.upper(),
                'confidence': round(confidence, 1),
                'distance':   round(smoothed, 1),
                'ttc':        ttc,
                'breached':   ttc_breach
            }

        return None

    def get_stochastic_sample(self):
        return len(self.sample_window)