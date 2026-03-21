import numpy as np
from filterpy.kalman import KalmanFilter

def iou(bb_test, bb_gt):
    xx1 = max(bb_test[0], bb_gt[0])
    yy1 = max(bb_test[1], bb_gt[1])
    xx2 = min(bb_test[2], bb_gt[2])
    yy2 = min(bb_test[3], bb_gt[3])
    w   = max(0.0, xx2 - xx1)
    h   = max(0.0, yy2 - yy1)
    intersection = w * h
    area_test = (bb_test[2]-bb_test[0]) * (bb_test[3]-bb_test[1])
    area_gt   = (bb_gt[2]-bb_gt[0])   * (bb_gt[3]-bb_gt[1])
    union = area_test + area_gt - intersection
    return intersection / union if union > 0 else 0.0

def associate_detections(detections, trackers, iou_threshold=0.3):
    if len(trackers) == 0:
        return np.empty((0,2),dtype=int), np.arange(len(detections)), np.empty((0,),dtype=int)
    iou_matrix = np.zeros((len(detections), len(trackers)))
    for d, det in enumerate(detections):
        for t, trk in enumerate(trackers):
            iou_matrix[d, t] = iou(det, trk)
    from scipy.optimize import linear_sum_assignment
    row_ind, col_ind = linear_sum_assignment(-iou_matrix)
    matched_indices = np.stack([row_ind, col_ind], axis=1)
    unmatched_dets  = [d for d in range(len(detections)) if d not in matched_indices[:,0]]
    unmatched_trks  = [t for t in range(len(trackers))   if t not in matched_indices[:,1]]
    matches = []
    for m in matched_indices:
        if iou_matrix[m[0], m[1]] < iou_threshold:
            unmatched_dets.append(m[0])
            unmatched_trks.append(m[1])
        else:
            matches.append(m.reshape(1,2))
    matches = np.concatenate(matches, axis=0) if matches else np.empty((0,2),dtype=int)
    return matches, np.array(unmatched_dets), np.array(unmatched_trks)

class KalmanBoxTracker:
    count = 0
    def __init__(self, bbox, label, distance):
        self.kf = KalmanFilter(dim_x=7, dim_z=4)
        self.kf.F = np.array([
            [1,0,0,0,1,0,0],
            [0,1,0,0,0,1,0],
            [0,0,1,0,0,0,1],
            [0,0,0,1,0,0,0],
            [0,0,0,0,1,0,0],
            [0,0,0,0,0,1,0],
            [0,0,0,0,0,0,1]
        ], dtype=float)
        self.kf.H = np.array([
            [1,0,0,0,0,0,0],
            [0,1,0,0,0,0,0],
            [0,0,1,0,0,0,0],
            [0,0,0,1,0,0,0]
        ], dtype=float)
        self.kf.R[2:,2:] *= 10.0
        self.kf.P[4:,4:] *= 1000.0
        self.kf.P        *= 10.0
        self.kf.Q[-1,-1] *= 0.01
        self.kf.Q[4:,4:] *= 0.01
        self.kf.x[:4]     = self._bbox_to_z(bbox)
        self.time_since_update = 0
        self.id              = KalmanBoxTracker.count
        KalmanBoxTracker.count += 1
        self.history         = []
        self.hits            = 0
        self.hit_streak      = 0
        self.age             = 0
        self.label           = label
        self.distance        = distance
        self.dist_history    = [distance] if distance else []
        self.speed_kmh       = 0.0

    def _bbox_to_z(self, bbox):
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        x = bbox[0] + w/2.0
        y = bbox[1] + h/2.0
        s = w * h
        r = w / float(h) if h > 0 else 1.0
        return np.array([[x],[y],[s],[r]], dtype=float)

    def _x_to_bbox(self, x):
        w = np.sqrt(abs(x[2]*x[3]))
        h = x[2]/w if w>0 else 0
        return np.array([
            x[0]-w/2.0, x[1]-h/2.0,
            x[0]+w/2.0, x[1]+h/2.0
        ]).flatten()

    def update(self, bbox, label, distance):
        self.time_since_update = 0
        self.history = []
        self.hits += 1
        self.hit_streak += 1
        self.label    = label
        self.distance = distance
        if distance:
            self.dist_history.append(distance)
            if len(self.dist_history) > 10:
                self.dist_history.pop(0)
            if len(self.dist_history) >= 3:
                diffs = [self.dist_history[i]-self.dist_history[i-1]
                         for i in range(1,len(self.dist_history))]
                avg_diff_cm_per_frame = abs(np.mean(diffs))
                cm_per_sec  = avg_diff_cm_per_frame * 30.0
                self.speed_kmh = round(cm_per_sec * 0.036, 1)
        self.kf.update(self._bbox_to_z(bbox))

    def predict(self):
        if self.kf.x[6]+self.kf.x[2] <= 0:
            self.kf.x[6] = 0.0
        self.kf.predict()
        self.age += 1
        if self.time_since_update > 0:
            self.hit_streak = 0
        self.time_since_update += 1
        self.history.append(self._x_to_bbox(self.kf.x))
        return self.history[-1]

    def get_state(self):
        return self._x_to_bbox(self.kf.x)

class SORTTracker:
    def __init__(self, max_age=5, min_hits=2, iou_threshold=0.3):
        self.max_age       = max_age
        self.min_hits      = min_hits
        self.iou_threshold = iou_threshold
        self.trackers      = []
        self.frame_count   = 0

    def update(self, detections):
        self.frame_count += 1
        trks = np.zeros((len(self.trackers), 4))
        to_del = []
        for t, trk in enumerate(trks):
            pos = self.trackers[t].predict()
            trks[t] = pos[:4]
            if np.any(np.isnan(pos)):
                to_del.append(t)
        for t in reversed(to_del):
            self.trackers.pop(t)
        trks = np.ma.compress_rows(np.ma.masked_invalid(trks))

        det_boxes = np.array([[d['x1'],d['y1'],d['x2'],d['y2']] for d in detections]) if detections else np.empty((0,4))
        matched, unmatched_dets, unmatched_trks = associate_detections(det_boxes, trks, self.iou_threshold)

        for m in matched:
            d = detections[m[0]]
            self.trackers[m[1]].update([d['x1'],d['y1'],d['x2'],d['y2']], d['label'], d['distance'])

        for i in unmatched_dets:
            d = detections[i]
            self.trackers.append(KalmanBoxTracker(
                [d['x1'],d['y1'],d['x2'],d['y2']], d['label'], d['distance']
            ))

        results = []
        for trk in reversed(self.trackers):
            if trk.time_since_update < self.max_age and (trk.hit_streak >= self.min_hits or self.frame_count <= self.min_hits):
                state = trk.get_state()
                results.append({
                    'id':        trk.id,
                    'label':     trk.label,
                    'distance':  trk.distance,
                    'speed_kmh': trk.speed_kmh,
                    'bbox':      state.tolist(),
                    'hits':      trk.hits
                })

        self.trackers = [t for t in self.trackers if t.time_since_update < self.max_age]
        return results