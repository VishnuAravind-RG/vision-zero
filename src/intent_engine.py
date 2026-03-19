import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import numpy as np
from collections import deque
from config.settings import HISTORY_SIZE, PUNCH_THRESHOLD, KICK_THRESHOLD, TACKLE_THRESHOLD, COOLDOWN_FRAMES

CONF_THRESHOLD = 0.4

class IntentEngine:
    def __init__(self):
        self.history  = deque(maxlen=HISTORY_SIZE)
        self.cooldown = 0

    def _get_point(self, keypoints, idx):
        if len(keypoints) <= idx:
            return None
        x, y, conf = float(keypoints[idx][0]), float(keypoints[idx][1]), float(keypoints[idx][2])
        if conf < CONF_THRESHOLD or (x == 0 and y == 0):
            return None
        return np.array([x, y])

    def evaluate(self, keypoints):
        if self.cooldown > 0:
            self.cooldown -= 1
            return None, 0.0

        if len(keypoints) < 17:
            return None, 0.0

        right_wrist = self._get_point(keypoints, 10)
        left_wrist  = self._get_point(keypoints, 9)
        right_ankle = self._get_point(keypoints, 16)
        left_ankle  = self._get_point(keypoints, 15)

        active_wrist = right_wrist if right_wrist is not None else left_wrist
        active_ankle = right_ankle if right_ankle is not None else left_ankle

        valid_pts = [keypoints[i] for i in range(len(keypoints))
                     if float(keypoints[i][2]) > CONF_THRESHOLD]
        if not valid_pts:
            return None, 0.0

        centroid_y = float(np.mean([float(p[1]) for p in valid_pts]))

        self.history.append({
            'wrist':      active_wrist,
            'ankle':      active_ankle,
            'centroid_y': centroid_y
        })

        if len(self.history) < HISTORY_SIZE:
            return None, 0.0

        first = self.history[0]
        last  = self.history[-1]

        punch_vel, kick_vel, tackle_drop = 0.0, 0.0, 0.0

        if first['wrist'] is not None and last['wrist'] is not None:
            punch_vel = float(np.linalg.norm(last['wrist'] - first['wrist']))

        if first['ankle'] is not None and last['ankle'] is not None:
            kick_vel = float(np.linalg.norm(last['ankle'] - first['ankle']))

        tackle_drop = last['centroid_y'] - first['centroid_y']

        if punch_vel > PUNCH_THRESHOLD:
            confidence = min(99.0, ((punch_vel - PUNCH_THRESHOLD) / PUNCH_THRESHOLD) * 100 + 60)
            self.history.clear()
            self.cooldown = COOLDOWN_FRAMES
            return "PUNCH", round(confidence, 1)

        if kick_vel > KICK_THRESHOLD:
            confidence = min(99.0, ((kick_vel - KICK_THRESHOLD) / KICK_THRESHOLD) * 100 + 60)
            self.history.clear()
            self.cooldown = COOLDOWN_FRAMES
            return "KICK", round(confidence, 1)

        if tackle_drop > TACKLE_THRESHOLD:
            confidence = min(99.0, ((tackle_drop - TACKLE_THRESHOLD) / TACKLE_THRESHOLD) * 100 + 60)
            self.history.clear()
            self.cooldown = COOLDOWN_FRAMES
            return "TACKLE", round(confidence, 1)

        return None, 0.0