import os
from dotenv import load_dotenv

load_dotenv()

KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
ZK_SECRET_KEY           = os.getenv("ZK_SECRET_KEY", "vision_zero_zk_secret").encode()
CAMERA_SOURCE           = int(os.getenv("CAMERA_SOURCE", 0))
ASSAULT_THRESHOLD       = float(os.getenv("ASSAULT_THRESHOLD", 120.0))
HISTORY_SIZE            = int(os.getenv("HISTORY_SIZE", 10))
KAFKA_TOPIC             = os.getenv("KAFKA_TOPIC", "vision_zero_alerts")
