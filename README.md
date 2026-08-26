# VISION-ZERO
### Real-Time Traffic-Sign ADAS with Tamper-Evident Alerting

> A distributed computer-vision driver-assistance system that detects traffic signs from a live camera feed, tracks them across frames, estimates distance and time-to-collision, and streams tamper-evident alerts to a live dashboard over Kafka.

---

## What It Does

VISION-ZERO watches a live camera feed (dashcam, webcam, or RTSP stream) and:

1. Detects traffic signs (stop signs, speed limits, pedestrian crossings, school zones, yield/warning signs, traffic lights) with **YOLOv8**.
2. Tracks each sign across frames with a **SORT (Simple Online and Realtime Tracking)** multi-object tracker, assigning a stable ID to every sign as the vehicle approaches it.
3. Smooths the monocular distance estimate for each tracked sign with a **Kalman filter**, and derives closing speed and **Time-To-Collision (TTC)** from it.
4. Fires an alert to a **Kafka** topic when a sign is close enough / approaching fast enough to matter, attaching an **HMAC-SHA256 tamper-evident proof** of the event.
5. A **Flask + Socket.IO** dashboard consumes those Kafka alerts in real time, independently re-derives the HMAC over the received event, and flags the alert `INVALID` if it doesn't match — a corrupted or spoofed message is caught instantly.

A separate optical-flow check on the same video stream also flags vehicles moving the wrong way down a lane.

---

## Architecture

```
RTSP / Webcam Stream
        │
        ▼
┌─────────────────────────────┐
│   EXTRACTOR                 │  extractor.py
│   • YOLOv8n sign detection  │
│   • SORT multi-object track │
│   • Optical-flow wrong-way  │
│   • RAM wipe after inference│
└────────────┬────────────────┘
             │  tracked sign + distance + speed
             ▼
┌─────────────────────────────┐
│   INTENT ENGINE             │  intent_engine.py
│   • Kalman distance filter  │
│   • Time-to-collision calc  │
│   • Confidence scoring      │
│   • Per-sign cooldown       │
└────────────┬────────────────┘
             │  ALERT: sign type + distance + TTC + confidence
             ▼
┌─────────────────────────────┐
│   KAFKA EGRESS               │  kafka_egress.py
│   • HMAC-SHA256 event proof │
│   • JSON payload to Kafka   │
└────────────┬────────────────┘
             │  {"event_type":"STOP SIGN","zk_proof":"0x..."}
             ▼
┌─────────────────────────────┐
│   DASHBOARD                 │  dashboard_server.py
│   • Kafka subscriber        │
│   • HMAC proof verification │
│   • Live web UI on :5000    │
└─────────────────────────────┘
```

---

## Why the Tamper-Evident Proof

Every alert carries an HMAC-SHA256 computed from the camera ID, the event timestamp, and a shared secret. The dashboard recomputes the same HMAC on receipt and does a constant-time comparison (`hmac.compare_digest`) before trusting the alert.

This is **not** a zero-knowledge proof or a cryptographic commitment scheme — it's a standard shared-secret message-authentication code, used here to detect corrupted or forged alerts in transit. That's an honest and useful guarantee on its own; it's called out here explicitly because an earlier version of this README overclaimed it as "ZK cryptography," which the code never actually implemented.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Computer Vision | YOLOv8n (Ultralytics) |
| Multi-Object Tracking | SORT (Kalman filter + Hungarian algorithm via SciPy) |
| Distance / TTC Estimation | Kalman filter over monocular bounding-box width |
| Message Integrity | HMAC-SHA256 |
| Message Broker | Apache Kafka + Zookeeper (Docker) |
| Dashboard | Flask + Flask-SocketIO + WebSockets |
| Infrastructure | Docker Compose |

---

## Project Structure

```
vision-zero/
├── src/
│   ├── extractor.py        # YOLOv8 sign detection + SORT tracking + optical-flow wrong-way check
│   ├── intent_engine.py     # Kalman distance/TTC smoothing + alert decision logic
│   ├── kafka_egress.py      # HMAC proof generation + Kafka producer
│   ├── dashboard_server.py  # Flask dashboard + Kafka consumer + proof verification
│   └── sort_tracker.py      # SORT multi-object tracker implementation
├── config/
│   └── settings.py          # Centralised config via .env
├── scripts/
│   ├── demo_fire.py         # Manually fire a valid or tampered alert for demoing
│   └── road_simulator.py    # Simulate a vehicle approaching signs without a camera
├── docker/
│   └── docker-compose.yml   # Kafka + Zookeeper
├── main.py                  # Entry point — runs the edge detection pipeline
├── requirements.txt
└── .env
```

`yolov8n.pt` is not committed — Ultralytics downloads it automatically on first run (see `.gitignore`).

---

## Setup & Installation

### Prerequisites
- Python 3.10+
- Docker + Docker Compose
- Webcam (or an RTSP stream / video file as `CAMERA_SOURCE`)

### 1. Clone the repository
```bash
git clone https://github.com/VishnuAravind-RG/vision-zero.git
cd vision-zero
```

### 2. Create virtual environment
```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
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
python -c "import ultralytics, cv2, numpy, confluent_kafka, dotenv, filterpy, scipy; print('ALL OK')"
```

---

## Running the System

Open 2–3 terminals:

**Terminal 1 — Live dashboard**
```bash
python src/dashboard_server.py
```
Open `http://localhost:5000`.

**Terminal 2 — Edge detection pipeline (needs a camera)**
```bash
python main.py
```

**Terminal 3 — No camera available? Simulate approaching signs instead**
```bash
python scripts/road_simulator.py
```

**Demo helpers**
```bash
# Fire one valid alert
python scripts/demo_fire.py

# Fire a deliberately tampered alert — dashboard shows INVALID
python scripts/demo_fire.py --tamper

# Fire an alert that breaches the danger threshold
python scripts/demo_fire.py --breach
```

---

## How Detection Works

For each tracked sign, the Kalman-smoothed distance and its derivative (closing velocity) give:

```
TTC = |smoothed_distance / (velocity * FPS)|
```

An alert fires when the sign is a recognized critical type **and** either:
- smoothed distance < `DANGER_DISTANCE_CM` (default 300cm), or
- computed TTC < `DANGER_TTC_SEC` (default 2.0s)

A per-sign cooldown (`COOLDOWN_FRAMES`) prevents duplicate alerts on the same sign while it's still in frame.

---

## The Alert Payload

```json
{
  "event": "TrafficSign",
  "event_type": "STOP SIGN",
  "severity": "CRITICAL",
  "confidence": 91.4,
  "distance_cm": 185.0,
  "ttc_seconds": 1.4,
  "speed_kmh": 42.0,
  "track_id": 7,
  "breached": true,
  "location": "Road_Camera_1",
  "timestamp": "1711234567.891",
  "zk_proof": "0xede880d838fa68fa..."
}
```

---

## Scalability

The edge node does the heavy compute (detection, tracking, filtering). The central Kafka broker only ever receives a small JSON payload when a sign crosses a danger threshold — the design scales horizontally with the number of camera nodes rather than the volume of raw video.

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

## Project History

This started at the hackathon as a physical-assault detection concept (pose-based punch/kick/tackle recognition) before pivoting mid-event to the traffic-sign ADAS system described above. This README used to describe the abandoned assault-detection version; it's now been rewritten to match what the code actually does.

## Built At

**Prayacthon 2026** — MIT Chromepet
Theme: Computer Vision
Stack: Python · YOLOv8 · Kafka · Flask · Docker

---

## License

MIT License — built for educational and demonstration purposes.
