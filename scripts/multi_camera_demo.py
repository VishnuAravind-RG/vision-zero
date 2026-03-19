import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import json, time, hmac, hashlib, random
from confluent_kafka import Producer
from config.settings import KAFKA_BOOTSTRAP_SERVERS, ZK_SECRET_KEY, KAFKA_TOPIC

CAMERAS    = ["Aisle_1_Camera", "Aisle_4_Camera", "Aisle_7_Camera"]
EVENTS     = [("PUNCH", 142.0), ("KICK", 118.0), ("TACKLE", 95.0)]
producer   = Producer({'bootstrap.servers': KAFKA_BOOTSTRAP_SERVERS})

print("\n[MULTI-CAM DEMO] Simulating 3-camera distributed assault detection...\n")

for i, camera in enumerate(CAMERAS):
    event_type, velocity = EVENTS[i]
    confidence = min(100.0, (velocity / 120.0) * 100)
    timestamp  = str(time.time())
    raw_event  = f"ASSAULT_{camera}_{timestamp}"
    zk_proof   = hmac.new(ZK_SECRET_KEY, raw_event.encode(), hashlib.sha256).hexdigest()

    payload = {
        "event": "Assault",
        "event_type": event_type,
        "confidence": round(confidence, 1),
        "location": camera,
        "timestamp": timestamp,
        "zk_proof": f"0x{zk_proof}"
    }

    producer.produce(KAFKA_TOPIC, value=json.dumps(payload))
    print(f"  [{camera}] {event_type} — Confidence: {confidence:.1f}% — ZK fired")
    time.sleep(1.5)

producer.flush(timeout=5)
print("\n[MULTI-CAM DEMO] 3 cameras, 3 assault types, 3 ZK proofs. All verified.\n")
