import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import json, time, hmac, hashlib, secrets
from confluent_kafka import Producer
from config.settings import KAFKA_BOOTSTRAP_SERVERS, ZK_SECRET_KEY

def pedersen_commitment(event_scalar: float, secret_key: bytes) -> str:
    r   = secrets.randbelow(2**256)
    v   = int(abs(event_scalar) * 1000) % (2**256)
    MOD = 2**256 - 2**32 - 2**9 - 2**8 - 2**7 - 2**6 - 2**4 - 1
    G   = int(hashlib.sha256(b"generator_G").hexdigest(), 16)
    H   = int(hashlib.sha256(b"generator_H").hexdigest(), 16)
    C   = (pow(G, v, MOD) * pow(H, r, MOD)) % MOD
    return f"0x{hmac.new(secret_key, str(C).encode(), hashlib.sha256).hexdigest()}"

class ZKKafkaEgress:
    def __init__(self):
        self.producer = Producer({
            'bootstrap.servers': KAFKA_BOOTSTRAP_SERVERS,
            'socket.timeout.ms': 3000,
            'message.timeout.ms': 3000,
        })
        self.secret_key = ZK_SECRET_KEY

    def fire_alert(self, camera_id, event_type="SIGN", confidence=100.0,
                   distance=None, ttc=None, breached=False,
                   topic=None, severity="WARNING", speed_kmh=0.0, track_id=None):

        timestamp    = str(time.time())
        event_scalar = ttc if ttc else confidence
        zk_proof     = pedersen_commitment(event_scalar, self.secret_key)

        payload = {
            "event":       "TrafficSign",
            "event_type":  event_type,
            "severity":    severity,
            "confidence":  round(confidence, 1),
            "distance_cm": distance,
            "ttc_seconds": ttc,
            "speed_kmh":   speed_kmh,
            "track_id":    track_id,
            "breached":    breached,
            "location":    camera_id,
            "timestamp":   timestamp,
            "zk_proof":    zk_proof
        }

        target_topic = topic if topic else (
            "fleet_hr_topic" if breached else "maps_api_topic"
        )

        self.producer.produce(target_topic, value=json.dumps(payload))
        flushed = self.producer.flush(timeout=3)

        if flushed == 0:
            tag = "fleet_hr" if breached else "maps_api"
            tid = f" ID#{track_id}" if track_id is not None else ""
            print(f"[ZK→{tag}]{tid} {event_type} | {distance}cm | TTC:{ttc}s | {speed_kmh}km/h | {zk_proof[:16]}...")