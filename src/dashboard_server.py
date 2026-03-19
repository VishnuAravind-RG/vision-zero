import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import json, hmac, hashlib, threading
from flask import Flask, render_template_string
from flask_socketio import SocketIO
from confluent_kafka import Consumer
from config.settings import KAFKA_BOOTSTRAP_SERVERS, ZK_SECRET_KEY, KAFKA_TOPIC

app = Flask(__name__)
socketio = SocketIO(app, cors_allowed_origins="*")

DASHBOARD_HTML = """
<!DOCTYPE html>
<html>
<head>
<title>VISION-ZERO — Live Threat Monitor</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body { background: #0a0a0f; color: #e0e0e0; font-family: 'Courier New', monospace; }
  .header { padding: 24px 32px; border-bottom: 1px solid #1a1a2e; display: flex; justify-content: space-between; align-items: center; }
  .logo { font-size: 22px; font-weight: bold; color: #fff; letter-spacing: 2px; }
  .logo span { color: #e74c3c; }
  .status { font-size: 12px; color: #27ae60; display: flex; align-items: center; gap: 8px; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: #27ae60; animation: pulse 1.5s infinite; }
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:0.3} }
  .grid { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 16px; padding: 24px 32px; }
  .camera-card { background: #111118; border: 1px solid #1a1a2e; border-radius: 12px; padding: 20px; transition: all 0.3s; }
  .camera-card.alert { border-color: #e74c3c; background: #1a0808; animation: flash 0.5s ease-in-out; }
  @keyframes flash { 0%{background:#3d0000} 100%{background:#1a0808} }
  .cam-id { font-size: 11px; color: #888; margin-bottom: 8px; letter-spacing: 1px; }
  .cam-status { font-size: 14px; color: #27ae60; }
  .cam-status.danger { color: #e74c3c; font-weight: bold; }
  .event-type { font-size: 28px; font-weight: bold; color: #e74c3c; margin: 8px 0; }
  .confidence { font-size: 13px; color: #f39c12; }
  .proof { font-size: 10px; color: #555; margin-top: 8px; word-break: break-all; }
  .verified { font-size: 11px; margin-top: 6px; padding: 3px 8px; border-radius: 4px; display: inline-block; }
  .verified.valid { background: #0d2b1a; color: #27ae60; border: 1px solid #27ae60; }
  .verified.invalid { background: #2b0d0d; color: #e74c3c; border: 1px solid #e74c3c; }
  .log { margin: 0 32px 32px; background: #111118; border: 1px solid #1a1a2e; border-radius: 12px; padding: 20px; max-height: 240px; overflow-y: auto; }
  .log-title { font-size: 11px; color: #888; letter-spacing: 1px; margin-bottom: 12px; }
  .log-entry { font-size: 12px; color: #aaa; padding: 4px 0; border-bottom: 1px solid #1a1a2e; }
  .log-entry span { color: #e74c3c; }
  .stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; padding: 0 32px 24px; }
  .stat { background: #111118; border: 1px solid #1a1a2e; border-radius: 12px; padding: 16px; text-align: center; }
  .stat-val { font-size: 32px; font-weight: bold; color: #fff; }
  .stat-label { font-size: 11px; color: #888; margin-top: 4px; }
  #total { color: #e74c3c; }
  #verified-count { color: #27ae60; }
</style>
</head>
<body>
<div class="header">
  <div class="logo">VISION<span>-ZERO</span></div>
  <div class="status"><div class="dot"></div>LIVE MONITORING — ZK-KINEMATIC PIPELINE ACTIVE</div>
</div>

<div class="stats">
  <div class="stat"><div class="stat-val" id="total">0</div><div class="stat-label">TOTAL THREATS</div></div>
  <div class="stat"><div class="stat-val" id="verified-count">0</div><div class="stat-label">VERIFIED VALID</div></div>
  <div class="stat"><div class="stat-val" id="tampered-count" style="color:#f39c12">0</div><div class="stat-label">TAMPERED PROOFS</div></div>
  <div class="stat"><div class="stat-val" id="cam-count" style="color:#3498db">3</div><div class="stat-label">CAMERAS ONLINE</div></div>
</div>

<div class="grid">
  <div class="camera-card" id="card-Aisle_1_Camera">
    <div class="cam-id">CAMERA NODE — AISLE 1</div>
    <div class="cam-status">MONITORING</div>
  </div>
  <div class="camera-card" id="card-Aisle_4_Camera">
    <div class="cam-id">CAMERA NODE — AISLE 4</div>
    <div class="cam-status">MONITORING</div>
  </div>
  <div class="camera-card" id="card-Aisle_7_Camera">
    <div class="cam-id">CAMERA NODE — AISLE 7</div>
    <div class="cam-status">MONITORING</div>
  </div>
</div>

<div class="log">
  <div class="log-title">EVENT LOG — CRYPTOGRAPHIC AUDIT TRAIL</div>
  <div id="log-entries"></div>
</div>

<script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.7.2/socket.io.min.js"></script>
<script>
  const socket = io();
  let total = 0, verified = 0, tampered = 0;

  socket.on('alert', function(data) {
    total++;
    document.getElementById('total').textContent = total;

    const card = document.getElementById('card-' + data.location);
    if (card) {
      card.classList.add('alert');
      card.innerHTML = `
        <div class="cam-id">CAMERA NODE — ${data.location.replace('_', ' ').toUpperCase()}</div>
        <div class="cam-status danger">THREAT DETECTED</div>
        <div class="event-type">${data.event_type || 'ASSAULT'}</div>
        <div class="confidence">Confidence: ${data.confidence || '---'}%</div>
        <div class="proof">ZK: ${data.zk_proof}</div>
        <div class="verified ${data.verified ? 'valid' : 'invalid'}">${data.verified ? 'PROOF VALID' : 'PROOF TAMPERED'}</div>
      `;
      if (data.verified) { verified++; document.getElementById('verified-count').textContent = verified; }
      else { tampered++; document.getElementById('tampered-count').textContent = tampered; }
      setTimeout(() => { card.classList.remove('alert'); }, 3000);
    }

    const log = document.getElementById('log-entries');
    const entry = document.createElement('div');
    entry.className = 'log-entry';
    entry.innerHTML = `[${new Date().toLocaleTimeString()}] <span>${data.event_type || 'ASSAULT'}</span> @ ${data.location} — ZK: ${data.zk_proof.substring(0,18)}... — ${data.verified ? 'VALID' : 'TAMPERED'}`;
    log.prepend(entry);
  });
</script>
</body>
</html>
"""

def verify_proof(camera_id, timestamp, received_proof):
    raw = f"ASSAULT_{camera_id}_{timestamp}"
    expected = hmac.new(ZK_SECRET_KEY, raw.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"0x{expected}", received_proof)

def kafka_listener():
    consumer = Consumer({
        'bootstrap.servers': KAFKA_BOOTSTRAP_SERVERS,
        'group.id': 'vision_zero_web_dashboard',
        'auto.offset.reset': 'latest',
    })
    consumer.subscribe([KAFKA_TOPIC])
    while True:
        msg = consumer.poll(timeout=0.5)
        if msg is None or msg.error():
            continue
        try:
            payload = json.loads(msg.value().decode('utf-8'))
            payload['verified'] = verify_proof(
                payload['location'],
                payload['timestamp'],
                payload['zk_proof']
            )
            socketio.emit('alert', payload)
        except Exception as e:
            print(f"[WARN] {e}")

@app.route('/')
def index():
    return render_template_string(DASHBOARD_HTML)

if __name__ == '__main__':
    t = threading.Thread(target=kafka_listener, daemon=True)
    t.start()
    print("\n[DASHBOARD] Running at http://localhost:5000")
    print("[DASHBOARD] Open this in your browser during the demo.\n")
    socketio.run(app, host='0.0.0.0', port=5000, debug=False)
