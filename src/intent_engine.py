import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import numpy as np
from collections import deque
from config.settings import ASSAULT_THRESHOLD, HISTORY_SIZE

CONF_THRESHOLD = 0.3

class IntentEngine:
    def __init__(self):
        self.history = deque(maxlen=HISTORY_SIZE)

    def _get_wrist(self, keypoints, idx):
        if len(keypoints) <= idx:
            return None
        x, y, conf = keypoints[idx][0], keypoints[idx][1], keypoints[idx][2]
        if conf < CONF_THRESHOLD:
            return None
        return np.array([x, y])

    def evaluate(self, keypoints):
        right_wrist = self._get_wrist(keypoints, 10)
        left_wrist  = self._get_wrist(keypoints, 9)

        active_wrist = right_wrist if right_wrist is not None else left_wrist
        if active_wrist is None:
            return False

        self.history.append(active_wrist)

        if len(self.history) == HISTORY_SIZE:
            velocity = np.linalg.norm(self.history[-1] - self.history[0])
            if velocity > ASSAULT_THRESHOLD:
                self.history.clear()
                return True

        return False
