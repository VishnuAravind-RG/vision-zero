import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import json, time, hmac, hashlib
from confluent_kafka import Producer
from config.settings import KAFKA_BOOTSTRAP_SERVERS, ZK_SECRET_KEY, KAFKA_TOPIC

def fire_demo(tamper=False):
    producer = Producer({'bootstrap.servers': KAFKA_BOOTSTRAP_SERVERS})

    location  = "Aisle_4_Camera"
    timestamp = str(time.time())
    raw_event = f"ASSAULT_{location}_{timestamp}"
    zk_proof  = hmac.new(ZK_SECRET_KEY, raw_event.encode(), hashlib.sha256).hexdigest()

    if tamper:
        zk_proof = "deadbeef" + zk_proof[8:]
        print("\n[DEMO] Firing TAMPERED proof — dashboard should show INVALID")
    else:
        print("\n[DEMO] Firing valid proof — dashboard should show VALID")

    payload = {
        "event": "Assault",
        "location": location,
        "timestamp": timestamp,
        "zk_proof": f"0x{zk_proof}"
    }

    producer.produce(KAFKA_TOPIC, value=json.dumps(payload))
    producer.flush(timeout=3)
    print(f"  ZK Proof : 0x{zk_proof[:20]}...")

if __name__ == "__main__":
    tamper_mode = len(sys.argv) > 1 and sys.argv[1] == "--tamper"
    fire_demo(tamper=tamper_mode)
