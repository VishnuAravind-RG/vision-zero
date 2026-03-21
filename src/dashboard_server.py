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
  .stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; padding: 24px 32px; }
  .stat { background: #111118; border: 1px solid #1a1a2e; border-radius: 12px; padding: 16px; text-align: center; }
  .stat-val { font-size: 32px; font-weight: bold; }
  .stat-label { font-size: 11px; color: #888; margin-top: 4px; letter-spacing: 1px; }
  .grid { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 16px; padding: 0 32px 24px; }
  .camera-card { background: #111118; border: 1px solid #1a1a2e; border-radius: 12px; padding: 20px; transition: all 0.3s; min-height: 160px; }
  .camera-card.alert { border-color: #e74c3c; background: #1a0808; animation: flash 0.4s ease-in-out; }
  .camera-card.tampered { border-color: #f39c12; background: #1a1200; animation: flash 0.4s ease-in-out; }
  @keyframes flash { 0%{opacity:0.3} 100%{opacity:1} }
  .cam-id { font-size: 11px; color: #888; margin-bottom: 8px; letter-spacing: 1px; }
  .cam-status { font-size: 14px; color: #27ae60; }
  .cam-status.danger { color: #e74c3c; font-weight: bold; }
  .cam-status.warn { color: #f39c12; font-weight: bold; }
  .event-type { font-size: 36px; font-weight: bold; color: #e74c3c; margin: 8px 0; }
  .event-type.tamper-text { color: #f39c12; }
  .confidence { font-size: 13px; color: #f39c12; margin-bottom: 6px; }
  .timestamp { font-size: 11px; color: #555; margin-bottom: 8px; }
  .proof { font-size: 10px; color: #444; word-break: break-all; margin-bottom: 8px; }
  .verified { font-size: 11px; padding: 4px 10px; border-radius: 4px; display: inline-block; font-weight: bold; }
  .verified.valid   { background: #0d2b1a; color: #27ae60; border: 1px solid #27ae60; }
  .verified.invalid { background: #2b1a00; color: #f39c12; border: 1px solid #f39c12; }
  .log { margin: 0 32px 32px; background: #111118; border: 1px solid #1a1a2e; border-radius: 12px; padding: 20px; max-height: 200px; overflow-y: auto; }
  .log-title { font-size: 11px; color: #888; letter-spacing: 1px; margin-bottom: 12px; }
  .log-entry { font-size: 12px; color: #aaa; padding: 5px 0; border-bottom: 1px solid #1a1a2e; display: flex; gap: 8px; }
  .log-entry .time { color: #555; min-width: 90px; }
  .log-entry .etype { min-width: 80px; }
  .log-entry .etype.punch  { color: #e74c3c; }
  .log-entry .etype.kick   { color: #e67e22; }
  .log-entry .etype.tackle { color: #9b59b6; }
  .log-entry .etype.tamper { color: #f39c12; }
  .log-entry .vstatus.valid   { color: #27ae60; }
  .log-entry .vstatus.invalid { color: #f39c12; }
</style>
</head>
<body>
<div class="header">
  <div class="logo">VISION<span>-ZERO</span></div>
  <div class="status"><div class="dot"></div>LIVE — ZK-KINEMATIC PIPELINE ACTIVE</div>
</div>

<div class="stats">
  <div class="stat"><div class="stat-val" id="total" style="color:#e74c3c">0</div><div class="stat-label">TOTAL THREATS</div></div>
  <div class="stat"><div class="stat-val" id="verified-count" style="color:#27ae60">0</div><div class="stat-label">VERIFIED VALID</div></div>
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

  function now() {
    return new Date().toLocaleTimeString('en-IN', {hour:'2-digit', minute:'2-digit', second:'2-digit'});
  }

  socket.on('alert', function(data) {
    total++;
    document.getElementById('total').textContent = total;

    const isTamper = !data.verified;
    const card = document.getElementById('card-' + data.location);

    if (card) {
      card.className = 'camera-card ' + (isTamper ? 'tampered' : 'alert');
      card.innerHTML = `
        <div class="cam-id">CAMERA NODE — ${data.location.replace(/_/g,' ').toUpperCase()}</div>
        <div class="cam-status ${isTamper ? 'warn' : 'danger'}">${isTamper ? 'TAMPER ATTEMPT' : 'THREAT DETECTED'}</div>
        <div class="event-type ${isTamper ? 'tamper-text' : ''}">${data.event_type || 'ASSAULT'}</div>
        <div class="confidence">Confidence: ${data.confidence || '---'}%</div>
        <div class="confidence">Distance: ${data.distance_cm ? data.distance_cm + ' cm' : '---'}</div>
        <div class="timestamp">Detected at: ${now()}</div>
        <div class="proof">ZK: ${data.zk_proof}</div>
        <div class="verified ${data.verified ? 'valid' : 'invalid'}">${data.verified ? 'PROOF VALID' : 'PROOF TAMPERED'}</div>
      `;

      if (data.verified) { verified++; document.getElementById('verified-count').textContent = verified; }
      else               { tampered++; document.getElementById('tampered-count').textContent = tampered; }

      setTimeout(() => {
        card.className = 'camera-card';
        card.innerHTML = '<div class="cam-id">CAMERA NODE — ' + data.location.replace(/_/g,' ').toUpperCase() + '</div><div class="cam-status">MONITORING</div>';
      }, 5000);
    }

    const eclass = (data.event_type || '').toLowerCase().includes('tamper') ? 'tamper' :
                   (data.event_type || '').toLowerCase().includes('punch')  ? 'punch'  :
                   (data.event_type || '').toLowerCase().includes('kick')   ? 'kick'   : 'tackle';

    const log = document.getElementById('log-entries');
    const entry = document.createElement('div');
    entry.className = 'log-entry';
    entry.innerHTML = `
      <span class="time">${now()}</span>
      <span class="etype ${eclass}">${data.event_type || 'ASSAULT'}</span>
      <span>${data.location}</span>
      <span style="color:#555">ZK: ${data.zk_proof.substring(0,18)}...</span>
      <span class="vstatus ${data.verified ? 'valid' : 'invalid'}">${data.verified ? 'VALID' : 'TAMPERED'}</span>
    `;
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