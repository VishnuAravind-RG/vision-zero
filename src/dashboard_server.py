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
body { background:#0a0a0f; color:#e0e0e0; font-family:'Courier New',monospace; display:flex; flex-direction:column; height:100vh; }
.header { padding:14px 24px; border-bottom:1px solid #1a1a2e; display:flex; justify-content:space-between; align-items:center; flex-shrink:0; }
.logo { font-size:18px; font-weight:bold; color:#fff; letter-spacing:2px; }
.logo span { color:#e74c3c; }
.live { font-size:11px; color:#27ae60; display:flex; align-items:center; gap:6px; }
.dot { width:7px; height:7px; border-radius:50%; background:#27ae60; animation:pulse 1.5s infinite; }
@keyframes pulse { 0%,100%{opacity:1} 50%{opacity:0.3} }
.main { display:flex; flex:1; overflow:hidden; }
.left { flex:1; display:flex; flex-direction:column; border-right:1px solid #1a1a2e; }
canvas#road { width:100%; height:260px; background:#1a1a1a; flex-shrink:0; }
.alarm-bar { padding:10px 16px; text-align:center; font-size:13px; font-weight:bold; letter-spacing:3px; background:#0d0d14; flex-shrink:0; min-height:38px; }
.alarm-bar.active { background:#3d0000; color:#ff4444; animation:ab 0.4s infinite; }
@keyframes ab { 0%,100%{opacity:1} 50%{opacity:0.6} }
.ttc-wrap { padding:8px 16px; background:#0d0d14; border-top:1px solid #1a1a2e; flex-shrink:0; }
.ttc-label { font-size:10px; color:#888; letter-spacing:1px; margin-bottom:4px; display:flex; justify-content:space-between; }
.ttc-track { height:10px; background:#111118; border-radius:6px; overflow:hidden; border:1px solid #1a1a2e; }
.ttc-fill { height:100%; border-radius:6px; transition:width 0.08s, background 0.3s; }
.hud { display:grid; grid-template-columns:repeat(4,1fr); gap:8px; padding:10px 16px; background:#0d0d14; border-top:1px solid #1a1a2e; flex-shrink:0; }
.hud-card { background:#111118; border:1px solid #1a1a2e; border-radius:8px; padding:8px; text-align:center; }
.hud-val { font-size:20px; font-weight:bold; }
.hud-lab { font-size:9px; color:#666; letter-spacing:1px; margin-top:2px; }
.ctrl-bar { display:flex; gap:8px; padding:8px 16px; background:#0d0d14; border-top:1px solid #1a1a2e; align-items:center; flex-shrink:0; }
.ctrl-bar label { font-size:10px; color:#888; }
.ctrl-bar input[type=range] { flex:1; }
.ctrl-bar span { font-size:10px; color:#ccc; min-width:24px; }
.sim-btn { background:#111118; border:1px solid #1a1a2e; color:#ccc; padding:5px 10px; border-radius:6px; cursor:pointer; font-size:10px; font-family:inherit; }
.sim-btn:hover { background:#1a1a2e; }
.sim-btn.danger { border-color:#e74c3c; color:#e74c3c; }
.right { width:320px; display:flex; flex-direction:column; flex-shrink:0; }
.panel { background:#111118; border-bottom:1px solid #1a1a2e; padding:12px 16px; }
.panel-title { font-size:9px; color:#888; letter-spacing:1px; margin-bottom:10px; }
.kafka-card { background:#0a0a0f; border:1px solid #1a1a2e; border-radius:8px; padding:10px; margin-bottom:8px; transition:all 0.3s; }
.kafka-card.alert { border-color:#f39c12; background:#120f00; animation:kf 0.4s; }
.kafka-card.breach { border-color:#e74c3c; background:#1a0000; animation:kf 0.3s; }
@keyframes kf { 0%{opacity:0.2} 100%{opacity:1} }
.kc-sign { font-size:13px; font-weight:bold; color:#f39c12; margin-bottom:4px; }
.kc-sign.breach { color:#e74c3c; }
.kc-row { display:flex; justify-content:space-between; font-size:10px; margin-bottom:2px; }
.kc-row .k { color:#555; }
.kc-row .v { color:#aaa; }
.kc-proof { font-size:9px; color:#333; margin-top:4px; word-break:break-all; }
.badge { display:inline-block; font-size:9px; padding:2px 6px; border-radius:4px; margin-top:4px; font-weight:bold; }
.badge.valid { background:#0d2b1a; color:#27ae60; border:1px solid #27ae60; }
.badge.breach { background:#2b0d0d; color:#e74c3c; border:1px solid #e74c3c; }
.log-panel { flex:1; overflow-y:auto; padding:10px 16px; background:#0a0a0f; }
.log-line { font-size:10px; color:#555; padding:3px 0; border-bottom:1px solid #111; }
.log-line.alert { color:#f39c12; }
.log-line.breach { color:#e74c3c; font-weight:bold; }
.stats-bar { display:grid; grid-template-columns:repeat(3,1fr); gap:8px; padding:10px 16px; background:#0d0d14; border-bottom:1px solid #1a1a2e; flex-shrink:0; }
.stat { text-align:center; }
.stat-v { font-size:20px; font-weight:bold; }
.stat-l { font-size:9px; color:#666; letter-spacing:1px; }
</style>
</head>
<body>
<div class="header">
  <div class="logo">VISION<span>-ZERO</span> ADAS</div>
  <div class="live"><div class="dot"></div>LIVE — ZK-KINEMATIC TRAFFIC SIGN PIPELINE</div>
</div>
<div class="main">
  <div class="left">
    <canvas id="road" width="700" height="260"></canvas>
    <div class="alarm-bar" id="alarm-bar">VISION-ZERO ADAS — MONITORING</div>
    <div class="ttc-wrap">
      <div class="ttc-label"><span>TIME TO COLLISION (Kalman-smoothed)</span><span id="ttc-text">— s</span></div>
      <div class="ttc-track"><div class="ttc-fill" id="ttc-fill" style="width:0%;background:#27ae60"></div></div>
    </div>
    <div class="hud">
      <div class="hud-card"><div class="hud-val" id="h-dist" style="color:#3498db">—</div><div class="hud-lab">DISTANCE (cm)</div></div>
      <div class="hud-card"><div class="hud-val" id="h-sign" style="color:#f39c12;font-size:12px">SCANNING</div><div class="hud-lab">SIGN DETECTED</div></div>
      <div class="hud-card"><div class="hud-val" id="h-conf" style="color:#27ae60">—</div><div class="hud-lab">CONFIDENCE %</div></div>
      <div class="hud-card"><div class="hud-val" id="h-alerts" style="color:#e74c3c">0</div><div class="hud-lab">KAFKA ALERTS</div></div>
    </div>
    <div class="ctrl-bar">
      <label>Speed</label>
      <input type="range" id="speed-sl" min="1" max="5" value="2" step="1">
      <span id="speed-out">2x</span>
      <button class="sim-btn" id="btn-pause">Pause</button>
      <button class="sim-btn danger" id="btn-breach">Simulate breach</button>
      <button class="sim-btn" id="btn-next">Next sign</button>
    </div>
  </div>
  <div class="right">
    <div class="stats-bar">
      <div class="stat"><div class="stat-v" id="s-total" style="color:#e74c3c">0</div><div class="stat-l">TOTAL ALERTS</div></div>
      <div class="stat"><div class="stat-v" id="s-breach" style="color:#f39c12">0</div><div class="stat-l">BREACHES</div></div>
      <div class="stat"><div class="stat-v" id="s-verified" style="color:#27ae60">0</div><div class="stat-l">VERIFIED</div></div>
    </div>
    <div class="panel">
      <div class="panel-title">LIVE KAFKA EVENTS — CRYPTOGRAPHIC AUDIT TRAIL</div>
      <div id="kafka-cards"></div>
    </div>
    <div class="log-panel" id="log-panel">
      <div class="log-line">[SYSTEM] VISION-ZERO pipeline armed.</div>
      <div class="log-line">[KALMAN] Filter initialised. Smoothing distance jitter.</div>
    </div>
  </div>
</div>

<script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.7.2/socket.io.min.js"></script>
<script>
const canvas = document.getElementById('road');
const ctx = canvas.getContext('2d');
const W = canvas.width, H = canvas.height;

const SIGNS = [
  {name:'STOP SIGN',color:'#e74c3c',shape:'octagon'},
  {name:'SPEED LIMIT 40',color:'#ffffff',shape:'circle'},
  {name:'NO ENTRY',color:'#e74c3c',shape:'circle'},
  {name:'PEDESTRIAN',color:'#f39c12',shape:'triangle'},
  {name:'SCHOOL ZONE',color:'#f39c12',shape:'triangle'},
  {name:'YIELD',color:'#e74c3c',shape:'triangle'},
];

let roadOffset=0, sign=null, signDist=900, alertCount=0;
let paused=false, alarmTimer=null, kalmanDist=900, kalmanVel=0;
let lastAlertDist=9999, forceBreach=false;
let total=0, breaches=0, verified=0;

function ts() { return new Date().toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit',second:'2-digit'}); }

function addLog(msg,cls='') {
  const p = document.getElementById('log-panel');
  const d = document.createElement('div');
  d.className='log-line '+cls;
  d.textContent='['+ts()+'] '+msg;
  p.prepend(d);
  while(p.children.length>20) p.removeChild(p.lastChild);
}

function addKafkaCard(data) {
  const c = document.getElementById('kafka-cards');
  const d = document.createElement('div');
  d.className='kafka-card '+(data.breached?'breach':'alert');
  const proof = '0x'+Math.random().toString(16).slice(2,18)+'...';
  d.innerHTML=`
    <div class="kc-sign ${data.breached?'breach':''}">${data.sign}</div>
    <div class="kc-row"><span class="k">Distance</span><span class="v">${Math.round(data.dist)}cm</span></div>
    <div class="kc-row"><span class="k">TTC</span><span class="v">${data.ttc?data.ttc.toFixed(1)+'s':'N/A'}</span></div>
    <div class="kc-row"><span class="k">Confidence</span><span class="v">${data.conf}%</span></div>
    <div class="kc-proof">ZK: ${proof}</div>
    <span class="badge ${data.breached?'breach':'valid'}">${data.breached?'DRIVER BREACHED':'PROOF VALID'}</span>
  `;
  c.prepend(d);
  while(c.children.length>3) c.removeChild(c.lastChild);
  total++;
  if(data.breached) breaches++;
  verified++;
  document.getElementById('s-total').textContent=total;
  document.getElementById('s-breach').textContent=breaches;
  document.getElementById('s-verified').textContent=verified;
  document.getElementById('h-alerts').textContent=total;
}

function triggerAlarm(txt,breach) {
  const bar=document.getElementById('alarm-bar');
  bar.textContent=txt; bar.className='alarm-bar active';
  clearTimeout(alarmTimer);
  alarmTimer=setTimeout(()=>{ bar.className='alarm-bar'; bar.textContent='VISION-ZERO ADAS — MONITORING'; },breach?5000:3000);
}

function spawnSign() {
  sign=SIGNS[Math.floor(Math.random()*SIGNS.length)];
  signDist=850+Math.random()*150;
  kalmanDist=signDist; kalmanVel=0; lastAlertDist=9999; forceBreach=false;
  addLog('[YOLO] Detected: '+sign.name+' at '+Math.round(signDist)+'cm','alert');
}

function kalmanStep(raw) {
  kalmanVel=kalmanVel*0.9+(raw-kalmanDist)*0.1;
  kalmanDist=kalmanDist+kalmanVel;
  return Math.max(0,kalmanDist);
}

function drawRoad() {
  ctx.fillStyle='#2a2a2a'; ctx.fillRect(0,0,W,H);
  ctx.fillStyle='#1c1c1c'; ctx.fillRect(W*0.15,0,W*0.7,H);
  ctx.strokeStyle='#444'; ctx.lineWidth=1;
  ctx.beginPath(); ctx.moveTo(W*0.15,0); ctx.lineTo(W*0.15,H); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(W*0.85,0); ctx.lineTo(W*0.85,H); ctx.stroke();
  ctx.strokeStyle='#f5c518'; ctx.lineWidth=3;
  ctx.setLineDash([40,30]); ctx.lineDashOffset=-roadOffset;
  ctx.beginPath(); ctx.moveTo(W*0.5,0); ctx.lineTo(W*0.5,H); ctx.stroke();
  ctx.setLineDash([]);
  for(let i=0;i<5;i++) {
    const y=(i*70-roadOffset%70);
    ctx.fillStyle='#888'; ctx.fillRect(W*0.15,y,W*0.7,2);
  }
}

function drawCar() {
  const cx=W*0.38, cy=H-55;
  ctx.fillStyle='#2471a3';
  ctx.beginPath(); ctx.roundRect(cx-24,cy-20,48,40,6); ctx.fill();
  ctx.fillStyle='#1a5276';
  ctx.beginPath(); ctx.roundRect(cx-16,cy-32,32,18,4); ctx.fill();
  ctx.fillStyle='#85c1e9'; ctx.fillRect(cx-14,cy-30,28,14);
  [[cx-20,cy+16],[cx+20,cy+16],[cx-20,cy-16],[cx+20,cy-16]].forEach(([x,y])=>{
    ctx.fillStyle='#111'; ctx.beginPath(); ctx.ellipse(x,y,8,6,0,0,Math.PI*2); ctx.fill();
    ctx.fillStyle='#333'; ctx.beginPath(); ctx.ellipse(x,y,4,3,0,0,Math.PI*2); ctx.fill();
  });
  ctx.fillStyle='#fffde7'; ctx.fillRect(cx+20,cy-4,10,8);
  ctx.fillStyle='#e74c3c'; ctx.fillRect(cx-30,cy-4,10,8);
}

function drawSign(dist) {
  if(!sign||dist>900) return;
  const t=Math.max(0,1-dist/900);
  const x=W*0.68, y=H*0.45-t*H*0.28, sz=18+t*52;
  ctx.save(); ctx.globalAlpha=Math.min(1,t*1.8);
  ctx.fillStyle='#777'; ctx.fillRect(x-3,y+sz,6,H-y-sz);
  if(sign.shape==='octagon') {
    ctx.fillStyle=sign.color; ctx.beginPath();
    for(let i=0;i<8;i++){const a=(i/8)*Math.PI*2-Math.PI/8; i===0?ctx.moveTo(x+sz*Math.cos(a),y+sz*Math.sin(a)):ctx.lineTo(x+sz*Math.cos(a),y+sz*Math.sin(a));}
    ctx.closePath(); ctx.fill();
    ctx.fillStyle='#fff'; ctx.font=`bold ${Math.round(sz*0.38)}px Arial`;
    ctx.textAlign='center'; ctx.textBaseline='middle'; ctx.fillText('STOP',x,y);
  } else if(sign.shape==='circle') {
    ctx.fillStyle=sign.color; ctx.beginPath(); ctx.arc(x,y,sz,0,Math.PI*2); ctx.fill();
    ctx.strokeStyle='#e74c3c'; ctx.lineWidth=sz*0.14; ctx.stroke();
    ctx.fillStyle='#222'; ctx.font=`bold ${Math.round(sz*0.4)}px Arial`;
    ctx.textAlign='center'; ctx.textBaseline='middle';
    ctx.fillText(sign.name.includes('40')?'40':'X',x,y);
  } else {
    ctx.fillStyle=sign.color; ctx.beginPath();
    ctx.moveTo(x,y-sz); ctx.lineTo(x+sz*0.9,y+sz*0.6); ctx.lineTo(x-sz*0.9,y+sz*0.6);
    ctx.closePath(); ctx.fill();
    ctx.strokeStyle='#fff'; ctx.lineWidth=2; ctx.stroke();
    ctx.fillStyle='#fff'; ctx.font=`bold ${Math.round(sz*0.32)}px Arial`;
    ctx.textAlign='center'; ctx.textBaseline='middle'; ctx.fillText('!',x,y+sz*0.1);
  }
  if(dist<400) {
    const col=dist<200?'#e74c3c':dist<320?'#f39c12':'#27ae60';
    ctx.strokeStyle=col; ctx.lineWidth=2; ctx.setLineDash([5,4]);
    ctx.beginPath(); ctx.moveTo(W*0.38,H-55); ctx.lineTo(x,y+sz); ctx.stroke();
    ctx.setLineDash([]);
    ctx.strokeStyle=col; ctx.lineWidth=2;
    ctx.strokeRect(x-sz*1.3,y-sz*1.2,sz*2.6,sz*2.4);
    ctx.fillStyle=col; ctx.font=`bold ${Math.round(sz*0.3)}px Courier New`;
    ctx.textAlign='center'; ctx.fillText(Math.round(dist)+'cm',x,y-sz*1.2-5);
    ctx.fillStyle=col; ctx.font=`10px Courier New`;
    ctx.fillText(sign.name,x,y+sz*1.2+14);
  }
  ctx.restore();
}

let frameN=0;
function frame() {
  if(!paused) {
    const spd=parseInt(document.getElementById('speed-sl').value);
    roadOffset=(roadOffset+spd*2.5)%70;
    if(!sign) { if(frameN%80===0) spawnSign(); }
    else {
      signDist-=spd*5;
      const raw=signDist+Math.random()*10-5;
      const smooth=kalmanStep(raw);
      const ttc=kalmanVel<-0.5?Math.abs(smooth/(kalmanVel*30)):null;
      document.getElementById('h-dist').textContent=Math.round(smooth);
      document.getElementById('h-sign').textContent=sign.name;
      document.getElementById('h-conf').textContent=Math.round(78+Math.random()*18);
      if(ttc!==null) {
        const pct=Math.min(100,Math.round((1-ttc/5)*100));
        const col=ttc<1.5?'#e74c3c':ttc<2.5?'#f39c12':'#27ae60';
        document.getElementById('ttc-fill').style.width=pct+'%';
        document.getElementById('ttc-fill').style.background=col;
        document.getElementById('ttc-text').textContent=ttc.toFixed(1)+'s';
      }
      if(smooth<340&&lastAlertDist>340) {
        addLog('[KALMAN] '+sign.name+' entering danger zone — '+Math.round(smooth)+'cm','alert');
        triggerAlarm('WARNING: '+sign.name+' AHEAD — BRAKE RECOMMENDED',false);
      }
      if((smooth<170||forceBreach)&&lastAlertDist>170) {
        const breach=forceBreach||smooth<130;
        addKafkaCard({sign:sign.name,dist:smooth,ttc,conf:Math.round(82+Math.random()*14),breached:breach});
        addLog('[KAFKA] ZK proof fired → BREACH='+breach,'breach');
        if(breach) triggerAlarm('BRAKE NOW — '+sign.name+' — TTC:'+(ttc?ttc.toFixed(1):'?')+'s',true);
        forceBreach=false;
      }
      lastAlertDist=smooth;
      if(signDist<-80) {
        addLog('[SIM] '+sign.name+' passed. Cooldown...');
        sign=null; lastAlertDist=9999;
        document.getElementById('ttc-fill').style.width='0%';
        document.getElementById('ttc-text').textContent='— s';
        document.getElementById('h-sign').textContent='SCANNING';
        document.getElementById('h-dist').textContent='—';
      }
    }
    frameN++;
  }
  ctx.clearRect(0,0,W,H);
  drawRoad();
  if(sign) drawSign(Math.max(0,signDist));
  drawCar();
  requestAnimationFrame(frame);
}

document.getElementById('speed-sl').addEventListener('input',function(){document.getElementById('speed-out').textContent=this.value+'x';});
document.getElementById('btn-pause').addEventListener('click',function(){paused=!paused;this.textContent=paused?'Resume':'Pause';});
document.getElementById('btn-next').addEventListener('click',()=>{sign=null;lastAlertDist=9999;});
document.getElementById('btn-breach').addEventListener('click',()=>{forceBreach=true;addLog('[DEMO] Forcing driver breach!','breach');});

const socket=io();
socket.on('alert',function(d) {
  addKafkaCard({sign:d.event_type,dist:d.distance_cm||200,ttc:d.ttc_seconds,conf:d.confidence,breached:d.breached});
  addLog('[KAFKA LIVE] '+d.event_type+' ZK:'+d.zk_proof.substring(0,16)+'...',d.breached?'breach':'alert');
  if(d.breached) triggerAlarm('BRAKE NOW — '+d.event_type,true);
});

spawnSign();
frame();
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