import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import hmac
import hashlib
import json
import time
from config.settings import ZK_SECRET_KEY

print("Pre-generating ZK proof bank...")

proofs = []
for i in range(20):
    timestamp = str(time.time() + i)
    raw = f"ASSAULT_Aisle_4_Camera_{timestamp}"
    proof = hmac.new(ZK_SECRET_KEY, raw.encode(), hashlib.sha256).hexdigest()
    proofs.append({
        "event": "Assault",
        "location": "Aisle_4_Camera",
        "timestamp": timestamp,
        "zk_proof": f"0x{proof}"
    })

with open('demo_proof_bank.json', 'w') as f:
    json.dump(proofs, f, indent=2)

print(f"Done — 20 proofs saved to demo_proof_bank.json")
