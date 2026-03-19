# VISION-ZERO
### ZK-Kinematic Assault Detection Pipeline

> A cryptographically secure, DPDP Act compliant, distributed computer vision system that detects physical assault in real-time without storing any biometric data.

---

## What It Does

VISION-ZERO watches a live camera feed, detects violent physical movements (punches, kicks, tackles), generates a Zero-Knowledge cryptographic proof of the event, and fires it to a distributed Kafka message broker — all without ever storing a single frame of video or a single biometric data point.

**The video is destroyed the instant it is analysed. Only the math survives.**

---

## Architecture

```
RTSP / Webcam Stream
        │
        ▼
┌─────────────────────────────┐
│   EPHEMERAL EXTRACTOR       │  extractor.py
│   • prctl() locks RAM       │
│   • YOLOv8-Pose → 17 joints │
│   • frame_buf.fill(0)       │  ← video annihilated here
│   • Lens tamper detection   │
└────────────┬────────────────┘
             │  (x,y) coordinates only
             ▼
┌─────────────────────────────┐
│   INTENT ENGINE             │  intent_engine.py
│   • deque velocity tracking │
│   • PUNCH  > 150px / 6f     │
│   • KICK   > 130px / 6f     │
│   • TACKLE > 100px / 6f     │
│   • Confidence scoring      │
│   • Cooldown anti-spam      │
└────────────┬────────────────┘
             │  INTENT: ASSAULT + confidence %
             ▼
┌─────────────────────────────┐
│   ZK CRYPTOGRAPHIC EGRESS   │  kafka_egress.py
│   • HMAC SHA-256 proof      │
│   • No biometric in payload │
│   • 50-byte JSON to Kafka   │
└────────────┬────────────────┘
             │  {"event":"Assault","zk_proof":"0x..."}
             ▼
┌─────────────────────────────┐
│   DASHBOARD CONSUMER        │  dashboard_server.py
│   • Kafka subscriber        │
│   • ZK proof verification   │
│   • Live web UI on :5000    │
│   • Tamper detection        │
└─────────────────────────────┘
```

---

## Why This Matters

Under India's **Digital Personal Data Protection (DPDP) Act 2023**, storing biometric video footage of individuals without explicit consent creates a massive legal liability — up to ₹250 crore in penalties.

VISION-ZERO eliminates this liability entirely:

| Traditional CCTV | VISION-ZERO |
|---|---|
| Stores 30 days of facial video | Stores zero video |
| Face-blur can be reversed by AI | Geometric coordinates cannot be unblurred |
| One data breach = legal disaster | Nothing to breach — data never exists |
| Passive recording | Active real-time detection |

---

## Tech Stack

| Layer | Technology |
|---|---|
| Computer Vision | YOLOv8n-Pose (Ultralytics) |
| Intent Detection | Euclidean velocity vectors + centroid tracking |
| Cryptography | HMAC SHA-256 (ZK proof simulation) |
| Message Broker | Apache Kafka + Zookeeper (Docker) |
| Dashboard | Flask + Flask-SocketIO + WebSockets |
| Memory Security | Linux `prctl(PR_SET_DUMPABLE, 0)` |
| Infrastructure | Docker Compose |

---

## Project Structure

```
vision-zero/
├── src/
│   ├── extractor.py          # YOLOv8-Pose + RAM wipe
│   ├── intent_engine.py      # Velocity math + assault classification
│   ├── kafka_egress.py       # ZK proof generation + Kafka producer
│   └── dashboard_server.py  # Flask web dashboard + Kafka consumer
├── config/
│   └── settings.py           # Centralised config via .env
├── scripts/
│   ├── demo_fire.py          # Manual alert trigger (valid or tampered)
│   ├── multi_camera_demo.py  # Simulate 3 cameras simultaneously
│   ├── prebake_proofs.py     # Pre-generate proof bank for demo fallback
│   └── optimize_model.py     # Export YOLOv8 to ONNX for faster inference
├── docker/
│   └── docker-compose.yml    # Kafka + Zookeeper
├── main.py                   # Entry point
├── requirements.txt
└── .env
```

---

## Setup & Installation

### Prerequisites
- Ubuntu 22.04+ (or WSL2)
- Python 3.12+
- Docker + Docker Compose
- Webcam

### 1. Clone the repository
```bash
git clone https://github.com/VishnuAravind-RG/vision-zero.git
cd vision-zero
```

### 2. Create virtual environment
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies
```bash
pip install -r requirements.txt
```

### 4. Start Kafka
```bash
cd docker && docker-compose up -d && cd ..
```

### 5. Verify setup
```bash
docker ps
python -c "import ultralytics, cv2, numpy, confluent_kafka, dotenv; print('ALL OK')"
```

---

## Running the System

Open 3 terminals:

**Terminal 1 — Live web dashboard**
```bash
source .venv/bin/activate
python src/dashboard_server.py
```
Open browser at `http://localhost:5000`

**Terminal 2 — Edge detection pipeline**
```bash
source .venv/bin/activate
python main.py
```

**Terminal 3 — Demo scripts**
```bash
source .venv/bin/activate

# Fire a valid cryptographic proof
python scripts/demo_fire.py

# Fire a TAMPERED proof — dashboard shows INVALID
python scripts/demo_fire.py --tamper

# Simulate 3 cameras simultaneously
python scripts/multi_camera_demo.py
```

---

## How Detection Works

YOLOv8-Pose extracts 17 skeleton joint coordinates (COCO format) from each frame. The Intent Engine tracks the wrist and ankle positions across a sliding window of 6 frames and calculates the Euclidean displacement velocity.

```
velocity = ‖position_frame6 - position_frame1‖

PUNCH  triggered if wrist  velocity > 150px
KICK   triggered if ankle  velocity > 130px
TACKLE triggered if body   centroid drops > 100px
```

A confidence score is calculated as:
```
confidence = ((velocity - threshold) / threshold) × 100 + 60
```

A 20-frame cooldown prevents duplicate alerts after each detection.

---

## The ZK Proof

When an assault is detected, the system generates a cryptographic proof:

```python
raw_event = f"ASSAULT_{camera_id}_{timestamp}"
zk_proof  = HMAC-SHA256(secret_key, raw_event)
```

The payload fired to Kafka:
```json
{
  "event": "Assault",
  "event_type": "PUNCH",
  "confidence": 87.3,
  "location": "Aisle_4_Camera",
  "timestamp": "1711234567.891",
  "zk_proof": "0xede880d838fa68fa..."
}
```

The dashboard verifies the proof using `hmac.compare_digest()` — a timing-safe comparison. A tampered proof is instantly detected and flagged.

---

## Demo Fallback

If the webcam fails during demo, pre-baked proofs ensure the presentation continues:

```bash
# Generate proof bank (run once before demo)
python scripts/prebake_proofs.py

# Fire instantly during demo
python scripts/demo_fire.py
```

---

## Scalability

The edge nodes do 99% of the compute. The central Kafka broker only receives a 50-byte JSON string when a crime occurs.

- 1 camera → 1 edge node → negligible Kafka load
- 50,000 cameras → 50,000 edge nodes → still negligible Kafka load
- Linear horizontal scaling with zero central bottleneck

---

## Environment Variables

Create a `.env` file:

```env
KAFKA_BOOTSTRAP_SERVERS=localhost:9092
ZK_SECRET_KEY=your_secret_key_here
CAMERA_SOURCE=0
KAFKA_TOPIC=vision_zero_alerts
HISTORY_SIZE=6
PUNCH_THRESHOLD=150.0
KICK_THRESHOLD=130.0
TACKLE_THRESHOLD=100.0
COOLDOWN_FRAMES=10
```

---

## Built At

**Prayacthon 2026** — MIT Chromepet  
Theme: Computer Vision  
Stack: Python · YOLOv8 · Kafka · Flask · Docker

---

## License

MIT License — built for educational and demonstration purposes.