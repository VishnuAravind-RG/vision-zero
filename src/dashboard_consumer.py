import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import json
import hmac
import hashlib
from confluent_kafka import Consumer
from config.settings import KAFKA_BOOTSTRAP_SERVERS, ZK_SECRET_KEY, KAFKA_TOPIC

def verify_zk_proof(camera_id, timestamp, received_proof, secret_key):
    raw_event = f"ASSAULT_{camera_id}_{timestamp}"
    expected = hmac.new(secret_key, raw_event.encode('utf-8'), hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"0x{expected}", received_proof)

def run_dashboard():
    consumer = Consumer({
        'bootstrap.servers': KAFKA_BOOTSTRAP_SERVERS,
        'group.id': 'vision_zero_dashboard',
        'auto.offset.reset': 'earliest',
    })
    consumer.subscribe([KAFKA_TOPIC])

    print("=" * 55)
    print("  VISION-ZERO Dashboard — Listening for alerts...")
    print("=" * 55)

    try:
        while True:
            msg = consumer.poll(timeout=1.0)
            if msg is None:
                continue
            if msg.error():
                print(f"[ERROR] {msg.error()}")
                continue

            payload = json.loads(msg.value().decode('utf-8'))
            verified = verify_zk_proof(
                payload['location'],
                payload['timestamp'],
                payload['zk_proof'],
                ZK_SECRET_KEY
            )

            print("\n" + "!" * 55)
            print(f"  *** ASSAULT DETECTED ***")
            print(f"  Location  : {payload['location']}")
            print(f"  Timestamp : {payload['timestamp']}")
            print(f"  ZK Proof  : {payload['zk_proof'][:20]}...")
            print(f"  Verified  : {'VALID' if verified else 'INVALID - TAMPERED'}")
            print("!" * 55 + "\n")

    except KeyboardInterrupt:
        pass
    finally:
        consumer.close()

if __name__ == "__main__":
    run_dashboard()
