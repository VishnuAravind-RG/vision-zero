import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import time, random, math
from src.intent_engine import IntentEngine
from src.kafka_egress import ZKKafkaEgress

SIGNS = [
    "STOP SIGN",
    "SPEED LIMIT 40",
    "NO ENTRY",
    "PEDESTRIAN CROSSING",
    "SCHOOL ZONE",
    "YIELD",
    "TRAFFIC LIGHT",
    "WARNING"
]

def simulate_approach(sign_name, start_dist=800.0, speed_cm_per_step=18.0):
    distance = start_dist
    jitter_history = []
    for _ in range(60):
        jitter = distance + random.uniform(-15, 15)
        jitter_history.append(jitter)
        yield {
            'label':    sign_name.lower(),
            'conf':     round(random.uniform(78, 97), 1),
            'distance': round(jitter, 1),
            'bbox_w':   round((60 * 700) / max(distance, 1), 1)
        }
        distance -= speed_cm_per_step
        if distance < 50:
            break
        time.sleep(0.05)

def run_simulation():
    intent_engine = IntentEngine()
    kafka_egress  = ZKKafkaEgress()

    print("=" * 55)
    print("  VISION-ZERO Road Simulator Active")
    print("  Simulating vehicle approaching traffic signs...")
    print("  Press Ctrl+C to stop.")
    print("=" * 55)

    scenario = 0
    while True:
        sign = SIGNS[scenario % len(SIGNS)]
        start_dist = random.uniform(600, 900)
        speed = random.uniform(14, 22)

        print(f"\n[SIM] Approaching: {sign} from {start_dist:.0f}cm at {speed:.0f}cm/step")

        breached = False
        for detection in simulate_approach(sign, start_dist, speed):
            result = intent_engine.evaluate(detection)
            if result and not breached:
                breached = True
                breach = result['ttc'] is not None and result['ttc'] < 2.0
                kafka_egress.fire_alert(
                    camera_id  = f"Road_Camera_{(scenario % 3) + 1}",
                    event_type = result['event_type'],
                    confidence = result['confidence'],
                    distance   = result['distance'],
                    ttc        = result.get('ttc'),
                    breached   = breach
                )

        scenario += 1
        pause = random.uniform(3, 6)
        print(f"[SIM] Next sign in {pause:.1f}s...")
        time.sleep(pause)

if __name__ == "__main__":
    run_simulation()