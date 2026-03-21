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
<title>VISION-ZERO — Traffic Sign ADAS</title>
<style>
  * { margin:0; padding:0; box-sizing:border-box; }
  body { background:#0a0a0f; color:#e0e0e0; font-family:'Courier New',monospace; }
  .header { padding:20px 28px; border-bottom:1px solid #1a1a2e; display:flex; justify-content:space-between; align-items:center; }
  .logo { font-size:20px; font-weight:bold; color:#fff; letter-spacing:2px; }
  .logo span { color:#e74c3c; }
  .live { font-size:11px; color:#27ae60; display:flex; align-items:center; gap:6px; }
  .dot { width:7px; height:7px; border-radius:50%; background:#27ae60; animation:pulse 1.5s infinite; }
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:0.3} }
  .stats { display:grid; grid-template-columns:repeat(5,1fr); gap:12px; padding:20px 28px; }
  .stat { background:#111118; border:1px solid #1a1a2e; border-radius:10px; padding:14px; text-align:center; }
  .stat-val { font-size:28px; font-weight:bold; }
  .stat-lab { font-size:10px; color:#888; margin-top:3px; letter-spacing:1px; }
  .adas-panel { margin:0 28px 20px; background:#111118; border:1px solid #1a1a2e; border-radius:12px; padding:20px; }
  .adas-title { font-size:11px; color:#888; letter-spacing:1px; margin-bottom:14px; }
  .adas-grid { display:grid; grid-template-columns:1fr 1fr 1fr; gap:16px; }
  .adas-card { background:#0a0a0f; border:1px solid #1a1a2e; border-radius:10px; padding:16px; min-height:140px; transition:all 0.3s; }
  .adas-card.warning { border-color:#f39c12; background:#120f00; animation:warn 0.5s ease; }
  .adas-card.danger  { border-color:#e74c3c; background:#1a0000; animation:danger-flash 0.3s ease; }
  @keyframes warn { 0%{opacity:0.3} 100%{opacity:1} }
  @keyframes danger-flash { 0%,50%{opacity:0.2} 100%{opacity:1} }
  .adas-cam { font-size:10px; color:#555; margin-bottom:6px; letter-spacing:1px; }
  .adas-status { font-size:12px; color:#27ae60; margin-bottom:8px; }
  .adas-status.warn { color:#f39c12; font-weight:bold; }
  .adas-status.danger { color:#e74c3c; font-weight:bold; }
  .sign-name { font-size:22px; font-weight:bold; color:#e74c3c; margin-bottom:6px; }
  .sign-name.warn { color:#f39c12; }
  .adas-row { display:flex; justify-content:space-between; font-size:11px; margin-bottom:4px; }
  .adas-row .k { color:#666; }
  .adas-row .v { color:#ccc; font-weight:500; }
  .adas-row .v.red { color:#e74c3c; }
  .adas-row .v.amber { color:#f39c12; }
  .breach-badge { display:inline-block; background:#3d0000; color:#e74c3c; border:1px solid #e74c3c; border-radius:4px; font-size:10px; padding:3px 8px; margin-top:8px; font-weight:bold; }
  .valid-badge { display:inline-block; background:#0d2b1a; color:#27ae60; border:1px solid #27ae60; border-radius:4px; font-size:10px; padding:3px 8px; margin-top:8px; }
  .alarm { display:none; position:fixed; top:0; left:0; right:0; z-index:100; background:#e74c3c; color:#fff; text-align:center; padding:18px; font-size:22px; font-weight:bold; letter-spacing:3px; animation:alarm-flash 0.4s infinite; }
  .alarm.show { display:block; }
  @keyframes alarm-flash { 0%,100%{opacity:1} 50%{opacity:0.7} }
  .log { margin:0 28px 28px; background:#111118; border:1px solid #1a1a2e; border-radius:12px; padding:16px; max-height:180px; overflow-y:auto; }
  .log-title { font-size:10px; color:#888; letter-spacing:1px; margin-bottom:10px; }
  .log-row { font-size:11px; color:#888; padding:4px 0; border-bottom:1px solid #111; display:flex; gap:8px; }
  .log-row .t { color:#444; min-width:80px; }
  .log-row .s { min-width:120px; }
  .log-row .s.danger { color:#e74c3c; }
  .log-row .s.warn { color:#f39c12; }
</style>
</head>
<body>
<div class="alarm" id="alarm">STOP SIGN AHEAD — BRAKE NOW</div>

<div class="header">
  <div class="logo">VISION<span>-ZERO</span> ADAS</div>
  <div class="live"><div class="dot"></div>LIVE — TRAFFIC SIGN DETECTION + TTC ACTIVE</div>
</div>

<div class="stats">
  <div class="stat"><div class="stat-val" id="s-total" style="color:#e74c3c">0</div><div class="stat-lab">SIGNS DETECTED</div></div>
  <div class="stat"><div class="stat-val" id="s-breach" style="color:#f39c12">0</div><div class="stat-lab">DRIVER BREACHES</div></div>
  <div class="stat"><div class="stat-val" id="s-verified" style="color:#27ae60">0</div><div class="stat-lab">PROOFS VERIFIED</div></div>
  <div class="stat"><div class="stat-val" id="s-sample" style="color:#3498db">—</div><div class="stat-lab">STOCHASTIC SAMPLE</div></div>
  <div class="stat"><div class="stat-val" id="s-ttc" style="color:#9b59b6">—</div><div class="stat-lab">LAST TTC (sec)</div></div>
</div>

<div class="adas-panel">
  <div class="adas-title">CAMERA NODES — LIVE DETECTION</div>
  <div class="adas-grid">
    <div class="adas-card" id="card-Road_Camera_1">
      <div class="adas-cam">ROAD CAMERA 1</div>
      <div class="adas-status">SCANNING</div>
    </div>
    <div class="adas-card" id="card-Road_Camera_2">
      <div class="adas-cam">ROAD CAMERA 2</div>
      <div class="adas-status">SCANNING</div>
    </div>
    <div class="adas-card" id="card-Road_Camera_3">
      <div class="adas-cam">ROAD CAMERA 3</div>
      <div class="adas-status">SCANNING</div>
    </div>
  </div>
</div>

<div class="log">
  <div class="log-title">CRYPTOGRAPHIC AUDIT TRAIL — DRIVER ACCOUNTABILITY LOG</div>
  <div id="log-rows"></div>
</div>

<script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.7.2/socket.io.min.js"></script>
<script>
  const socket = io();
  let total=0, breaches=0, verified=0;
  let alarmTimer;

  function ts() {
    return new Date().toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit',second:'2-digit'});
  }

  socket.on('alert', function(d) {
    total++;
    document.getElementById('s-total').textContent = total;
    if (d.ttc_seconds) document.getElementById('s-ttc').textContent = d.ttc_seconds.toFixed(1);
    if (d.sample_count) document.getElementById('s-sample').textContent = d.sample_count;
    if (d.verified) { verified++; document.getElementById('s-verified').textContent = verified; }
    if (d.breached) { breaches++; document.getElementById('s-breach').textContent = breaches; }

    const card = document.getElementById('card-' + d.location);
    if (card) {
      card.className = 'adas-card ' + (d.breached ? 'danger' : 'warning');
      const ttcStr = d.ttc_seconds ? d.ttc_seconds.toFixed(1) + 's' : 'N/A';
      const distStr = d.distance_cm ? Math.round(d.distance_cm) + 'cm' : 'N/A';
      card.innerHTML = `
        <div class="adas-cam">${d.location.replace(/_/g,' ').toUpperCase()}</div>
        <div class="adas-status ${d.breached?'danger':'warn'}">${d.breached?'BREACH DETECTED':'SIGN ALERT'}</div>
        <div class="sign-name ${d.breached?'':'warn'}">${d.event_type}</div>
        <div class="adas-row"><span class="k">Distance</span><span class="v ${d.distance_cm<200?'red':'amber'}">${distStr}</span></div>
        <div class="adas-row"><span class="k">TTC</span><span class="v ${d.ttc_seconds&&d.ttc_seconds<2?'red':'amber'}">${ttcStr}</span></div>
        <div class="adas-row"><span class="k">Confidence</span><span class="v">${d.confidence}%</span></div>
        <div class="adas-row"><span class="k">ZK Proof</span><span class="v">${d.zk_proof.substring(0,14)}...</span></div>
        ${d.breached ? '<div class="breach-badge">DRIVER IGNORED ALARM</div>' : '<div class="valid-badge">PROOF VALID</div>'}
      `;

      if (d.breached) {
        const alarm = document.getElementById('alarm');
        alarm.textContent = d.event_type + ' AHEAD — BRAKE NOW';
        alarm.classList.add('show');
        clearTimeout(alarmTimer);
        alarmTimer = setTimeout(() => alarm.classList.remove('show'), 4000);
      }

      setTimeout(() => {
        card.className = 'adas-card';
        card.innerHTML = `<div class="adas-cam">${d.location.replace(/_/g,' ').toUpperCase()}</div><div class="adas-status">SCANNING</div>`;
      }, 6000);
    }

    const log = document.getElementById('log-rows');
    const row = document.createElement('div');
    row.className = 'log-row';
    row.innerHTML = `
      <span class="t">${ts()}</span>
      <span class="s ${d.breached?'danger':'warn'}">${d.event_type}</span>
      <span>${d.distance_cm?Math.round(d.distance_cm)+'cm':'—'}</span>
      <span>TTC:${d.ttc_seconds?d.ttc_seconds.toFixed(1):'—'}s</span>
      <span style="color:#555">ZK:${d.zk_proof.substring(0,14)}...</span>
      <span style="color:${d.breached?'#e74c3c':'#27ae60'}">${d.breached?'BREACHED':'ALERTED'}</span>
    `;
    log.prepend(row);
  });
</script>
</body>
</html>
"""

def verify_proof(camera_id, timestamp, received_proof):
    raw = f"SIGN_{camera_id}_{timestamp}"
    expected = hmac.new(ZK_SECRET_KEY, raw.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"0x{expected}", received_proof)

def kafka_listener():
    consumer = Consumer({
        'bootstrap.servers': KAFKA_BOOTSTRAP_SERVERS,
        'group.id': 'vision_zero_adas_dashboard',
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
    socketio.run(app, host='0.0.0.0', port=5000, debug=False)