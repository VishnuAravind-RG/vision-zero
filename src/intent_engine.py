import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from collections import deque

CRITICAL_SIGNS = [
    'stop', 'speed limit', 'no entry', 'warning',
    'yield', 'traffic light', 'pedestrian', 'school zone'
]
DISTANCE_ALERT_CM  = 300.0
COOLDOWN_FRAMES    = 25

class IntentEngine:
    def __init__(self):
        self.cooldown = 0
        self.seen     = {}

    def evaluate(self, detection):
        if self.cooldown > 0:
            self.cooldown -= 1
            return False

        label    = detection['label'].lower()
        conf     = detection['conf']
        distance = detection['distance']

        if conf < 40.0:
            return False

        is_critical = any(sign in label for sign in CRITICAL_SIGNS)
        is_close    = distance is not None and distance < DISTANCE_ALERT_CM

        if is_critical or is_close:
            self.cooldown = COOLDOWN_FRAMES
            print(f"[SIGN] {label.upper()} | Conf: {conf}% | Distance: {distance}cm")
            return True

        return False