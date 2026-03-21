import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import json, time, hmac, hashlib
from confluent_kafka import Producer
from config.settings import KAFKA_BOOTSTRAP_SERVERS, ZK_SECRET_KEY, KAFKA_TOPIC

class ZKKafkaEgress:
    def __init__(self):
        self.producer = Producer({
            'bootstrap.servers': KAFKA_BOOTSTRAP_SERVERS,
            'socket.timeout.ms': 3000,
            'message.timeout.ms': 3000,
        })
        self.secret_key = ZK_SECRET_KEY

    def generate_zk_proof(self, payload_string):
        return hmac.new(self.secret_key, payload_string.encode('utf-8'), hashlib.sha256).hexdigest()

    def fire_alert(self, camera_id, event_type="SIGN", confidence=100.0,
                   distance=None, ttc=None, breached=False):
        timestamp = str(time.time())
        raw_event = f"SIGN_{camera_id}_{timestamp}"
        zk_proof  = self.generate_zk_proof(raw_event)

        payload = {
            "event":       "TrafficSign",
            "event_type":  event_type,
            "confidence":  round(confidence, 1),
            "distance_cm": distance,
            "ttc_seconds": ttc,
            "breached":    breached,
            "location":    camera_id,
            "timestamp":   timestamp,
            "zk_proof":    f"0x{zk_proof}"
        }

        self.producer.produce(KAFKA_TOPIC, value=json.dumps(payload))
        flushed = self.producer.flush(timeout=3)

        breach_str = " *** DRIVER BREACHED ***" if breached else ""
        if flushed == 0:
            print(f"[ALERT]{breach_str} {event_type} | {distance}cm | TTC:{ttc}s | ZK:0x{zk_proof[:14]}...")