import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import json, time, hmac, hashlib
from confluent_kafka import Producer
from config.settings import KAFKA_BOOTSTRAP_SERVERS, ZK_SECRET_KEY, KAFKA_TOPIC

def fire_demo(breached=False, tamper=False, sign="STOP SIGN", camera="Road_Camera_1"):
    producer = Producer({'bootstrap.servers': KAFKA_BOOTSTRAP_SERVERS})
    timestamp = str(time.time())
    raw_event = f"SIGN_{camera}_{timestamp}"
    zk_proof  = hmac.new(ZK_SECRET_KEY, raw_event.encode(), hashlib.sha256).hexdigest()

    if tamper:
        zk_proof = "deadbeef" + zk_proof[8:]

    payload = {
        "event":        "TrafficSign",
        "event_type":   sign,
        "confidence":   91.4,
        "distance_cm":  185.0,
        "ttc_seconds":  1.4 if breached else 3.2,
        "breached":     breached,
        "sample_count": 7,
        "location":     camera,
        "timestamp":    timestamp,
        "zk_proof":     f"0x{zk_proof}"
    }

    producer.produce(KAFKA_TOPIC, value=json.dumps(payload))
    producer.flush(timeout=3)

    mode = "TAMPERED" if tamper else ("BREACH" if breached else "NORMAL")
    print(f"\n[DEMO:{mode}] {sign} @ {camera}")
    print(f"  Distance : 185cm | TTC: {payload['ttc_seconds']}s")
    print(f"  Breached : {breached}")
    print(f"  ZK Proof : 0x{zk_proof[:20]}...\n")

if __name__ == "__main__":
    import sys
    args = sys.argv[1:]
    fire_demo(
        breached = "--breach" in args,
        tamper   = "--tamper" in args,
        sign     = "STOP SIGN"
    )