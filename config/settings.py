import os
from dotenv import load_dotenv

load_dotenv()

KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
ZK_SECRET_KEY           = os.getenv("ZK_SECRET_KEY", "vision_zero_zk_secret").encode()
CAMERA_SOURCE           = int(os.getenv("CAMERA_SOURCE", 0))
KAFKA_TOPIC             = os.getenv("KAFKA_TOPIC", "vision_zero_alerts")

HISTORY_SIZE     = int(os.getenv("HISTORY_SIZE", 6))
PUNCH_THRESHOLD  = float(os.getenv("PUNCH_THRESHOLD", 150.0))
KICK_THRESHOLD   = float(os.getenv("KICK_THRESHOLD", 130.0))
TACKLE_THRESHOLD = float(os.getenv("TACKLE_THRESHOLD", 100.0))
COOLDOWN_FRAMES  = int(os.getenv("COOLDOWN_FRAMES", 10))