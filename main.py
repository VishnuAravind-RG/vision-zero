import sys, os
sys.path.insert(0, os.path.dirname(__file__))

import signal

from src.extractor import EphemeralExtractor
from src.intent_engine import IntentEngine
from src.kafka_egress import ZKKafkaEgress

def main():
    intent_engine = IntentEngine()
    kafka_egress  = ZKKafkaEgress()
    extractor     = EphemeralExtractor()

    def handle_shutdown(sig, frame):
        print("\n\n[SHUTDOWN] Signal received. Closing pipeline cleanly...")
        sys.exit(0)

    signal.signal(signal.SIGINT, handle_shutdown)
    signal.signal(signal.SIGTERM, handle_shutdown)

    print("=" * 55)
    print("  VISION-ZERO Edge Node Active")
    print("  RAM Locked. Skeleton extractor armed.")
    print("  Monitoring kinetic vectors...")
    print("  Press Ctrl+C to stop cleanly.")
    print("=" * 55)

    extractor.process_stream(intent_engine, kafka_egress)

    print("\n[SHUTDOWN] Pipeline stopped. All buffers cleared.")

if __name__ == "__main__":
    main()
