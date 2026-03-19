import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import json
import time
import hmac
import hashlib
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

    def fire_alert(self, camera_id):
        timestamp = str(time.time())
        raw_event = f"ASSAULT_{camera_id}_{timestamp}"
        zk_proof = self.generate_zk_proof(raw_event)

        payload = {
            "event": "Assault",
            "location": camera_id,
            "timestamp": timestamp,
            "zk_proof": f"0x{zk_proof}"
        }

        self.producer.produce(KAFKA_TOPIC, value=json.dumps(payload))
        flushed = self.producer.flush(timeout=3)
        if flushed > 0:
            print(f"[WARN] {flushed} message(s) failed to deliver.")
        else:
            print(f"\n[ALERT FIRED] ZK-Proof → Kafka: 0x{zk_proof[:16]}...\n")
