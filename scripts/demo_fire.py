import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import json
from confluent_kafka import Producer
from config.settings import KAFKA_BOOTSTRAP_SERVERS, KAFKA_TOPIC

with open('demo_proof_bank.json') as f:
    proofs = json.load(f)

producer = Producer({'bootstrap.servers': KAFKA_BOOTSTRAP_SERVERS})
proof = proofs[0]
producer.produce(KAFKA_TOPIC, value=json.dumps(proof))
producer.flush(timeout=3)

print(f"\n[DEMO ALERT FIRED]")
print(f"  Location : {proof['location']}")
print(f"  ZK Proof : {proof['zk_proof'][:20]}...")
