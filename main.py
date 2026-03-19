import sys, os, signal
sys.path.insert(0, os.path.dirname(__file__))

from src.extractor import EphemeralExtractor
from src.intent_engine import IntentEngine
from src.kafka_egress import ZKKafkaEgress

def main():
    intent_engine = IntentEngine()
    kafka_egress  = ZKKafkaEgress()
    extractor     = EphemeralExtractor()

    def handle_shutdown(sig, frame):
        print("\n[SHUTDOWN] Pipeline stopped cleanly.")
        sys.exit(0)

    signal.signal(signal.SIGINT,  handle_shutdown)
    signal.signal(signal.SIGTERM, handle_shutdown)

    print("=" * 55)
    print("  VISION-ZERO Edge Node Active")
    print("  RAM Locked. Skeleton extractor armed.")
    print("  Detecting: PUNCH / KICK / TACKLE")
    print("  Press Ctrl+C to stop.")
    print("=" * 55)

    extractor.process_stream(intent_engine, kafka_egress)

if __name__ == "__main__":
    main()
