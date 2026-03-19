import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import numpy as np
from collections import deque
from config.settings import HISTORY_SIZE

CONF_THRESHOLD   = 0.3
PUNCH_THRESHOLD  = 120.0
KICK_THRESHOLD   = 100.0
TACKLE_THRESHOLD = 80.0

class IntentEngine:
    def __init__(self):
        self.history = deque(maxlen=HISTORY_SIZE)

    def _get_point(self, keypoints, idx):
        if len(keypoints) <= idx:
            return None
        x, y, conf = keypoints[idx][0], keypoints[idx][1], keypoints[idx][2]
        if conf < CONF_THRESHOLD:
            return None
        return np.array([x, y])

    def evaluate(self, keypoints):
        if len(keypoints) < 17:
            return None, 0.0

        right_wrist = self._get_point(keypoints, 10)
        left_wrist  = self._get_point(keypoints, 9)
        right_ankle = self._get_point(keypoints, 16)
        left_ankle  = self._get_point(keypoints, 15)

        active_wrist = right_wrist if right_wrist is not None else left_wrist
        active_ankle = right_ankle if right_ankle is not None else left_ankle

        valid_pts = [keypoints[i] for i in range(len(keypoints))
                     if keypoints[i][2] > CONF_THRESHOLD]
        if not valid_pts:
            return None, 0.0

        centroid_y = float(np.mean([p[1] for p in valid_pts]))
        self.history.append({
            'wrist': active_wrist,
            'ankle': active_ankle,
            'centroid_y': centroid_y
        })

        if len(self.history) == HISTORY_SIZE:
            first = self.history[0]
            last  = self.history[-1]

            punch_vel = float(np.linalg.norm(last['wrist'] - first['wrist'])) if (
                first['wrist'] is not None and last['wrist'] is not None) else 0.0
            kick_vel = float(np.linalg.norm(last['ankle'] - first['ankle'])) if (
                first['ankle'] is not None and last['ankle'] is not None) else 0.0
            tackle_drop = last['centroid_y'] - first['centroid_y']

            if punch_vel > PUNCH_THRESHOLD:
                confidence = min(100.0, (punch_vel / PUNCH_THRESHOLD) * 100)
                self.history.clear()
                return "PUNCH", confidence

            if kick_vel > KICK_THRESHOLD:
                confidence = min(100.0, (kick_vel / KICK_THRESHOLD) * 100)
                self.history.clear()
                return "KICK", confidence

            if tackle_drop > TACKLE_THRESHOLD:
                confidence = min(100.0, (tackle_drop / TACKLE_THRESHOLD) * 100)
                self.history.clear()
                return "TACKLE", confidence

        return None, 0.0
