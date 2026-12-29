"""Live dashboard: consumes signed alerts from Kafka and verifies them.

The consumer subscribes to every topic the pipeline routes to. An earlier
version subscribed only to the primary topic while the pipeline published to
the fleet/maps routing topics, so live alerts never reached the UI at all and
only the demo script appeared to work.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import argparse
import json
import threading

from flask import Flask, Response, jsonify, render_template_string
from flask_socketio import SocketIO

from config.settings import (
    DASHBOARD_HOST,
    DASHBOARD_PORT,
    DASHBOARD_TOPICS,
    KAFKA_BOOTSTRAP_SERVERS,
    ZK_SECRET_KEY,
)
from src.kafka_egress import verify_tamper_proof
from src.logging_config import configure_logging, get_logger

log = get_logger(__name__)

app = Flask(__name__)
socketio = SocketIO(app, cors_allowed_origins="*")

STATS = {"received": 0, "verified": 0, "rejected": 0}

# Set when the dashboard is started with --video; None means simulator mode.
VIDEO_WORKER = None
VIDEO_NAME = ""


DASHBOARD_HTML = """
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>VISION-ZERO — Traffic Sign ADAS</title>
<style>
* { margin:0; padding:0; box-sizing:border-box; }
body { background:#0a0a0f; color:#e0e0e0; font-family:'Courier New',monospace; display:flex; flex-direction:column; height:100vh; overflow:hidden; }
.header { padding:12px 24px; border-bottom:1px solid #1a1a2e; display:flex; justify-content:space-between; align-items:center; flex-shrink:0; }
.logo { font-size:18px; font-weight:bold; color:#fff; letter-spacing:2px; }
.logo span { color:#e74c3c; }
.live { font-size:11px; color:#27ae60; display:flex; align-items:center; gap:6px; }
.dot { width:7px; height:7px; border-radius:50%; background:#27ae60; animation:pulse 1.5s infinite; }
@keyframes pulse { 0%,100%{opacity:1}50%{opacity:0.3} }
.main { display:flex; flex:1; overflow:hidden; }
.left { flex:1; display:flex; flex-direction:column; border-right:1px solid #1a1a2e; overflow:hidden; }
canvas#road { display:block; width:100%; flex-shrink:0; }
.feed-wrap { position:relative; background:#000; flex-shrink:0; line-height:0; }
.feed-wrap img { display:block; width:100%; height:auto; }
.src-tag { font-size:9px; letter-spacing:1px; color:#27ae60; border:1px solid #27ae60; border-radius:4px; padding:2px 6px; }
.speed-banner { background:#0d0d14; border-top:1px solid #1a1a2e; padding:6px 16px; display:flex; align-items:center; gap:16px; flex-shrink:0; }
.speed-val { font-size:22px; font-weight:bold; color:#3498db; }
.speed-label { font-size:10px; color:#555; letter-spacing:1px; }
.track-pill { background:#111118; border:1px solid #1a1a2e; border-radius:99px; padding:3px 10px; font-size:10px; color:#888; }
.track-pill.active { border-color:#27ae60; color:#27ae60; }
.alarm-bar { padding:9px; text-align:center; font-size:12px; font-weight:bold; letter-spacing:2px; background:#0d0d14; flex-shrink:0; color:#444; min-height:36px; border-top:1px solid #1a1a2e; }
.alarm-bar.on { background:#3d0000; color:#ff5555; animation:fl 0.4s infinite; }
@keyframes fl { 0%,100%{opacity:1}50%{opacity:0.5} }
.ttc-wrap { padding:7px 16px; background:#0d0d14; border-top:1px solid #1a1a2e; flex-shrink:0; }
.ttc-lbl { font-size:9px; color:#666; letter-spacing:1px; margin-bottom:4px; display:flex; justify-content:space-between; }
.ttc-track { height:9px; background:#111118; border-radius:5px; overflow:hidden; }
.ttc-bar { height:100%; border-radius:5px; transition:width 0.06s, background 0.3s; width:0%; background:#27ae60; }
.hud { display:grid; grid-template-columns:repeat(5,1fr); gap:7px; padding:8px 16px; background:#0d0d14; border-top:1px solid #1a1a2e; flex-shrink:0; }
.hc { background:#111118; border-radius:8px; padding:8px; text-align:center; }
.hv { font-size:18px; font-weight:bold; }
.hl { font-size:9px; color:#555; letter-spacing:1px; margin-top:2px; }
.ctrls { display:flex; gap:8px; padding:7px 16px; background:#0d0d14; border-top:1px solid #1a1a2e; align-items:center; flex-shrink:0; }
.ctrls label { font-size:10px; color:#666; }
.ctrls input { flex:1; }
.ctrls span { font-size:10px; color:#bbb; min-width:24px; }
.btn { background:#111118; border:1px solid #1a1a2e; color:#aaa; padding:5px 10px; border-radius:6px; cursor:pointer; font-size:10px; font-family:inherit; }
.btn:hover { background:#1a1a2e; }
.btn.red { border-color:#c0392b; color:#e74c3c; }
.right { width:320px; display:flex; flex-direction:column; flex-shrink:0; overflow:hidden; }
.stats-bar { display:grid; grid-template-columns:repeat(3,1fr); gap:7px; padding:10px 14px; background:#0d0d14; border-bottom:1px solid #1a1a2e; flex-shrink:0; }
.stat { text-align:center; }
.sv { font-size:20px; font-weight:bold; }
.sl { font-size:9px; color:#555; letter-spacing:1px; }
.chart-panel { background:#0d0d14; border-bottom:1px solid #1a1a2e; padding:10px 14px; flex-shrink:0; }
.chart-title { font-size:9px; color:#666; letter-spacing:1px; margin-bottom:8px; display:flex; justify-content:space-between; }
.chart-wrap { height:90px; position:relative; }
.ptitle { font-size:9px; color:#666; letter-spacing:1px; padding:8px 14px 5px; border-bottom:1px solid #1a1a2e; flex-shrink:0; }
.kwrap { padding:8px 14px; flex-shrink:0; }
.kcard { background:#0a0a0f; border:1px solid #1a1a2e; border-radius:8px; padding:10px; margin-bottom:7px; transition:all 0.3s; }
.kcard.kal { border-color:#f39c12; background:#120f00; animation:kf 0.4s; }
.kcard.kbr { border-color:#e74c3c; background:#1a0000; animation:kf 0.3s; }
@keyframes kf { 0%{opacity:0.2}100%{opacity:1} }
.ksign { font-size:12px; font-weight:bold; color:#f39c12; margin-bottom:4px; display:flex; justify-content:space-between; align-items:center; }
.ksign.r { color:#e74c3c; }
.kid { font-size:10px; background:#1a1a2e; padding:1px 6px; border-radius:99px; color:#888; font-weight:normal; }
.krow { display:flex; justify-content:space-between; font-size:10px; margin-bottom:2px; }
.kk { color:#555; } .kv { color:#aaa; }
.kproof { font-size:9px; color:#333; margin-top:4px; word-break:break-all; }
.badge { display:inline-block; font-size:9px; padding:2px 6px; border-radius:4px; margin-top:4px; font-weight:bold; }
.bv { background:#0d2b1a; color:#27ae60; border:1px solid #27ae60; }
.bb2 { background:#2b0d0d; color:#e74c3c; border:1px solid #e74c3c; }
.bw { background:#2b1f00; color:#f39c12; border:1px solid #f39c12; }
.logp { flex:1; overflow-y:auto; padding:8px 14px; background:#0a0a0f; }
.ll { font-size:10px; color:#444; padding:3px 0; border-bottom:1px solid #0f0f0f; }
.ll.a { color:#f39c12; } .ll.b { color:#e74c3c; font-weight:bold; }
.ctrls, .header { flex-wrap:wrap; gap:8px; }
.btn:focus-visible { outline:3px solid #ffb648; }
@media (max-width:800px) {
  body, .main, .left, .right { height:auto; overflow:visible; }
  .main { flex-direction:column; }
  .right { width:100%; }
  .hud { grid-template-columns:repeat(3,minmax(0,1fr)); }
  .btn { padding:10px; font-size:13px; }
}
</style>
</head>
<body>
<div class="header">
  <div class="logo">VISION<span>-ZERO</span> ADAS</div>
  <a class="btn" target="_blank" rel="noopener" href="{{ url_for('static', filename='audit.html') }}">Review exported alerts (new tab)</a>
  <div class="live"><div class="dot"></div>LIVE — SORT TRACKING | KALMAN TTC | HMAC AUDIT</div>
</div>
<div class="main">
  <div class="left">
    {% if video_mode %}
    <div class="feed-wrap">
      <img id="feed" src="/video_feed" alt="Live annotated video feed">
    </div>
    {% else %}
    <canvas id="road" width="700" height="260"></canvas>
    {% endif %}
    <div class="speed-banner">
      <div><div class="speed-val" id="spd-val">0</div><div class="speed-label">KM/H EST.</div></div>
      <div style="flex:1;display:flex;gap:6px;flex-wrap:wrap;padding:0 8px;" id="track-pills"></div>
      <div style="font-size:10px;color:#555">TRACK IDs ACTIVE</div>
    </div>
    <div class="alarm-bar" id="alm">VISION-ZERO ADAS — MONITORING</div>
    <div class="ttc-wrap">
      <div class="ttc-lbl"><span>TIME TO COLLISION (Kalman-smoothed)</span><span id="ttc-v">—</span></div>
      <div class="ttc-track"><div class="ttc-bar" id="ttc-b"></div></div>
    </div>
    <div class="hud">
      <div class="hc"><div class="hv" id="hd" style="color:#3498db">—</div><div class="hl">DISTANCE cm</div></div>
      <div class="hc"><div class="hv" id="hs" style="color:#f39c12;font-size:10px">SCANNING</div><div class="hl">SIGN</div></div>
      <div class="hc"><div class="hv" id="hc2" style="color:#27ae60">—</div><div class="hl">CONFIDENCE %</div></div>
      <div class="hc"><div class="hv" id="hspd" style="color:#3498db">—</div><div class="hl">SPEED km/h</div></div>
      <div class="hc"><div class="hv" id="ha" style="color:#e74c3c">0</div><div class="hl">KAFKA ALERTS</div></div>
    </div>
    <div class="ctrls">
      {% if video_mode %}
      <span class="src-tag">SOURCE</span>
      <span id="src-name" style="flex:1;color:#888;font-size:10px">{{ video_name }}</span>
      <span id="worker-stats" style="font-size:10px;color:#666">—</span>
      <button class="btn" id="bexp" onclick="exportSession()">Export audit</button>
      {% else %}
      <label for="sp">Speed</label>
      <input type="range" id="sp" min="1" max="5" value="2" step="1">
      <span id="sp-o">2x</span>
      <button class="btn" id="bp">Pause</button>
      <button class="btn red" id="bb">Simulate breach</button>
      <button class="btn" id="bn">Next sign</button>
      <button class="btn" id="bexp" onclick="exportSession()">Export audit</button>
      {% endif %}
    </div>
  </div>
  <div class="right">
    <div class="stats-bar">
      <div class="stat"><div class="sv" id="st" style="color:#e74c3c">0</div><div class="sl">ALERTS</div></div>
      <div class="stat"><div class="sv" id="sb" style="color:#f39c12">0</div><div class="sl">BREACHES</div></div>
      <div class="stat"><div class="sv" id="sv2" style="color:#27ae60">0</div><div class="sl">VERIFIED</div></div>
    </div>
    <div class="chart-panel">
      <div class="chart-title">
        <span>CONFIDENCE HISTORY — raw vs kalman-smoothed</span>
        <span id="conf-live" style="color:#27ae60">—%</span>
      </div>
      <div class="chart-wrap"><canvas id="conf-chart"></canvas></div>
    </div>
    <div class="ptitle">LIVE KAFKA — CRYPTOGRAPHIC AUDIT TRAIL</div>
    <div class="kwrap" id="kw"></div>
    <div class="logp" id="logp">
      <div class="ll">[SYSTEM] VISION-ZERO pipeline armed.</div>
      <div class="ll">[SORT] Multi-object tracker initialised.</div>
      <div class="ll">[KALMAN] Distance filter ready.</div>
    </div>
  </div>
</div>

<script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.7.2/socket.io.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.0/chart.umd.min.js"></script>
<script>
// In video mode the left panel is a real MJPEG feed from the pipeline, so the
// canvas simulator below is never created or started.
const VIDEO_MODE = {{ video_mode|tojson }};
const cv=document.getElementById('road');
const cx=cv?cv.getContext('2d'):null, W=cv?cv.width:0, H=cv?cv.height:0;
const SIGNS=[
  {name:'STOP SIGN',shape:'oct',col:'#cc2222'},
  {name:'SPEED LIMIT 40',shape:'cir',col:'#cc2222'},
  {name:'NO ENTRY',shape:'cir2',col:'#cc2222'},
  {name:'PEDESTRIAN',shape:'tri',col:'#e67e22'},
  {name:'SCHOOL ZONE',shape:'tri',col:'#e67e22'},
  {name:'YIELD',shape:'tri',col:'#cc2222'},
];
let roadT=0,sign=null,sDist=900,kD=900,kV=0;
let alerts=0,paused=false,lastA=9999,forceB=false;
let almTimer=null,nxt=40,fc=0,conf=85,tot=0,brs=0,ver=0;
let simSpeed=0,simTrackId=0;
let sessionLog=[];
let rawConfHistory=[], smoothConfHistory=[], confLabels=[];
let activeTracks={};

const spd=()=>parseInt(document.getElementById('sp').value);
const ts=()=>new Date().toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit',second:'2-digit'});

function addLog(msg,cls=''){
  const p=document.getElementById('logp');
  const d=document.createElement('div');
  d.className='ll '+cls; d.textContent='['+ts()+'] '+msg;
  p.prepend(d);
  while(p.children.length>25)p.removeChild(p.lastChild);
}

function updateTrackPills(trackId, label) {
  activeTracks[trackId] = {label, ts: Date.now()};
  const wrap = document.getElementById('track-pills');
  wrap.innerHTML = '';
  Object.entries(activeTracks).forEach(([id, data]) => {
    if(Date.now() - data.ts < 8000) {
      const p = document.createElement('span');
      p.className = 'track-pill active';
      p.textContent = `#${id} ${data.label.split(' ')[0].toUpperCase()}`;
      wrap.appendChild(p);
    }
  });
}

// `data.proof` is null for locally simulated events. Only alerts that actually
// arrived over Kafka carry a proof, and only those are counted as verified --
// the previous version fabricated a random hex string here and incremented the
// VERIFIED counter for every card, including simulated ones.
function addCard(data){
  const w=document.getElementById('kw');
  const d=document.createElement('div');
  const sev = data.severity || 'WARNING';
  const sevClass = sev==='CRITICAL'?'kbr':'kal';
  d.className='kcard '+sevClass;
  const simulated = !data.proof;
  const proofTxt = simulated
    ? 'SIMULATED — no cryptographic proof'
    : 'HMAC: '+data.proof.substring(0,26)+'...';
  const tidStr = data.track_id!==null&&data.track_id!==undefined ? `<span class="kid">ID#${data.track_id}</span>` : '';
  const badgeClass = sev==='CRITICAL'?'bb2':sev==='WARNING'?'bw':'bv';
  const badgeTxt = data.breached?'DRIVER BREACHED':sev;
  let verifyBadge='';
  if(!simulated){
    verifyBadge = data.verified
      ? '<span class="badge bv">PROOF VALID</span>'
      : '<span class="badge bb2">TAMPERED — REJECTED</span>';
  } else {
    verifyBadge = '<span class="badge bw">SIMULATED</span>';
  }
  d.innerHTML=`
    <div class="ksign ${sev==='CRITICAL'?'r':''}">${data.sign} ${tidStr}</div>
    <div class="krow"><span class="kk">Distance</span><span class="kv">${Number.isFinite(data.dist)?Math.round(data.dist)+'cm':'—'}</span></div>
    <div class="krow"><span class="kk">TTC</span><span class="kv">${Number.isFinite(data.ttc)?data.ttc.toFixed(1)+'s':'N/A'}</span></div>
    <div class="krow"><span class="kk">Speed</span><span class="kv">${data.speed||0} km/h</span></div>
    <div class="krow"><span class="kk">Confidence</span><span class="kv">${data.conf}%</span></div>
    <div class="kproof">${proofTxt}</div>
    <span class="badge ${badgeClass}">${badgeTxt}</span> ${verifyBadge}
  `;
  w.prepend(d);
  while(w.children.length>3)w.removeChild(w.lastChild);
  tot++;
  if(data.breached)brs++;
  if(!simulated && data.verified)ver++;
  document.getElementById('st').textContent=tot;
  document.getElementById('sb').textContent=brs;
  document.getElementById('sv2').textContent=ver;
  document.getElementById('ha').textContent=tot;
  sessionLog.push({...data, ts: ts()});
}

function alarm(txt,hard){
  const el=document.getElementById('alm');
  el.textContent=txt; el.className='alarm-bar on';
  clearTimeout(almTimer);
  almTimer=setTimeout(()=>{el.className='alarm-bar';el.textContent='VISION-ZERO ADAS — MONITORING';},hard?5000:3000);
  if(hard) {
    try { const ac=new AudioContext(); const osc=ac.createOscillator(); osc.connect(ac.destination); osc.frequency.setValueAtTime(880,ac.currentTime); osc.start(); osc.stop(ac.currentTime+0.15); } catch(e){}
  }
}

function exportSession(){
  const blob=new Blob([JSON.stringify(sessionLog,null,2)],{type:'application/json'});
  const a=document.createElement('a'); a.href=URL.createObjectURL(blob);
  a.download='vision_zero_audit_'+Date.now()+'.json'; a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}

const confCtx = document.getElementById('conf-chart').getContext('2d');
const confChart = new Chart(confCtx, {
  type:'line',
  data:{
    labels:[],
    datasets:[
      {label:'Raw',data:[],borderColor:'#555',borderWidth:1,pointRadius:0,tension:0},
      {label:'Smoothed',data:[],borderColor:'#27ae60',borderWidth:2,pointRadius:0,tension:0.4,fill:false}
    ]
  },
  options:{
    responsive:true, maintainAspectRatio:false, animation:false,
    plugins:{legend:{display:false}},
    scales:{
      x:{display:false},
      y:{min:40,max:100,grid:{color:'rgba(255,255,255,0.05)'},ticks:{color:'#555',font:{size:9}}}
    }
  }
});

function pushConfidence(raw, smooth) {
  const maxPts = 40;
  rawConfHistory.push(raw);
  smoothConfHistory.push(smooth);
  confLabels.push('');
  if(rawConfHistory.length > maxPts) {
    rawConfHistory.shift(); smoothConfHistory.shift(); confLabels.shift();
  }
  confChart.data.labels = confLabels;
  confChart.data.datasets[0].data = rawConfHistory;
  confChart.data.datasets[1].data = smoothConfHistory;
  confChart.update('none');
  document.getElementById('conf-live').textContent = Math.round(smooth)+'%';
}

function spawnSign(){
  sign=SIGNS[Math.floor(Math.random()*SIGNS.length)];
  sDist=880+Math.random()*120; kD=sDist; kV=0; lastA=9999; forceB=false;
  simTrackId = Math.floor(Math.random()*100);
  addLog('[SORT] New track ID#'+simTrackId+' — '+sign.name,'a');
  updateTrackPills(simTrackId, sign.name);
}

function kalman(raw){kV=kV*0.85+(raw-kD)*0.15;kD=kD+kV;return Math.max(0,kD);}

function sky(){cx.fillStyle='#08090f';cx.fillRect(0,0,W,H*0.42);for(let i=0;i<70;i++){const x=(i*179)%W,y=(i*61)%(H*0.4);cx.fillStyle=`rgba(255,255,255,${0.2+(i%5)*0.12})`;cx.beginPath();cx.arc(x,y,i%4===0?1.2:0.6,0,Math.PI*2);cx.fill();}cx.fillStyle='#111c0a';cx.fillRect(0,H*0.42,W,H*0.05);}

function road(){
  const hz=H*0.42,vx=W*0.5;
  cx.fillStyle='#1e1e1e';cx.beginPath();cx.moveTo(vx-60,hz);cx.lineTo(0,H);cx.lineTo(W,H);cx.lineTo(vx+60,hz);cx.closePath();cx.fill();
  cx.strokeStyle='#444';cx.lineWidth=1;cx.beginPath();cx.moveTo(vx-60,hz);cx.lineTo(0,H);cx.stroke();cx.beginPath();cx.moveTo(vx+60,hz);cx.lineTo(W,H);cx.stroke();
  const steps=16;for(let i=0;i<steps;i++){const t=((i/steps)+roadT)%1;if(i%2===0){cx.strokeStyle='#ccc';cx.lineWidth=1.5+t*4;cx.beginPath();cx.moveTo(vx,hz+(H-hz)*t);cx.lineTo(vx,hz+(H-hz)*Math.min(1,t+0.04));cx.stroke();}}
  for(let i=0;i<10;i++){const t=((i/10)+roadT*1.2)%1,y=hz+(H-hz)*t,hw=60+(W*0.5-60)*t;cx.strokeStyle=`rgba(70,70,70,${t*0.35})`;cx.lineWidth=0.5;cx.beginPath();cx.moveTo(vx-hw,y);cx.lineTo(vx+hw,y);cx.stroke();}
}

function drawSign(dist){
  if(!sign||dist>950)return;
  const hz=H*0.42,t=Math.max(0,1-dist/950),vx=W*0.5;
  const sx=vx+55+t*(W*0.18),sy=hz+(H*0.35-hz)*t-10,sz=10+t*52;
  cx.fillStyle='#888';cx.fillRect(sx-2.5,sy+sz*0.9,5,sz*2.2*(0.3+t*0.7));
  cx.save();cx.globalAlpha=Math.min(1,t*2.2);
  if(sign.shape==='oct'){cx.fillStyle=sign.col;cx.beginPath();for(let i=0;i<8;i++){const a=(i/8)*Math.PI*2-Math.PI/8;i===0?cx.moveTo(sx+sz*Math.cos(a),sy+sz*Math.sin(a)):cx.lineTo(sx+sz*Math.cos(a),sy+sz*Math.sin(a));}cx.closePath();cx.fill();cx.strokeStyle='#fff';cx.lineWidth=sz*0.07;cx.stroke();cx.fillStyle='#fff';cx.font=`bold ${Math.max(7,~~(sz*0.38))}px Arial`;cx.textAlign='center';cx.textBaseline='middle';cx.fillText('STOP',sx,sy);}
  else if(sign.shape==='cir'){cx.fillStyle='#fff';cx.beginPath();cx.arc(sx,sy,sz,0,Math.PI*2);cx.fill();cx.strokeStyle='#cc2222';cx.lineWidth=sz*0.2;cx.stroke();cx.fillStyle='#111';cx.font=`bold ${Math.max(7,~~(sz*0.44))}px Arial`;cx.textAlign='center';cx.textBaseline='middle';cx.fillText('40',sx,sy);}
  else if(sign.shape==='cir2'){cx.fillStyle='#cc2222';cx.beginPath();cx.arc(sx,sy,sz,0,Math.PI*2);cx.fill();cx.fillStyle='#fff';cx.fillRect(sx-sz*0.55,sy-sz*0.15,sz*1.1,sz*0.3);}
  else{cx.fillStyle=sign.col;cx.beginPath();cx.moveTo(sx,sy-sz);cx.lineTo(sx+sz*0.87,sy+sz*0.5);cx.lineTo(sx-sz*0.87,sy+sz*0.5);cx.closePath();cx.fill();cx.strokeStyle='#fff';cx.lineWidth=sz*0.07;cx.stroke();cx.fillStyle='#fff';cx.font=`bold ${Math.max(7,~~(sz*0.38))}px Arial`;cx.textAlign='center';cx.textBaseline='middle';cx.fillText('!',sx,sy+sz*0.1);}
  if(dist<420){
    const col=dist<180?'#e74c3c':dist<320?'#f39c12':'#2ecc71';
    const bx=sx-sz*1.3,by=sy-sz*1.1,bw=sz*2.6,bh=sz*2.2;
    cx.strokeStyle=col;cx.lineWidth=Math.max(1.5,sz*0.05);cx.strokeRect(bx,by,bw,bh);
    [[bx,by],[bx+bw,by],[bx,by+bh],[bx+bw,by+bh]].forEach(([ex,ey])=>{cx.strokeStyle=col;cx.lineWidth=1.5;cx.beginPath();cx.moveTo(ex-9,ey);cx.lineTo(ex+9,ey);cx.stroke();cx.beginPath();cx.moveTo(ex,ey-9);cx.lineTo(ex,ey+9);cx.stroke();});
    cx.strokeStyle=col;cx.lineWidth=1;cx.setLineDash([4,3]);cx.beginPath();cx.moveTo(W*0.5,H-30);cx.lineTo(sx,sy+sz*0.9);cx.stroke();cx.setLineDash([]);
    cx.fillStyle=col;cx.font=`bold ${Math.max(9,~~(sz*0.3))}px Courier New`;cx.textAlign='center';cx.fillText(Math.round(dist)+'cm',sx,by-7);
    cx.font=`${Math.max(8,~~(sz*0.22))}px Courier New`;cx.fillText('ID#'+simTrackId+' '+sign.name,sx,by+bh+13);
  }
  cx.restore();
}

function porsche(){
  const bx=W*0.5,by=H-22;cx.save();
  cx.fillStyle='#8B0000';cx.beginPath();cx.moveTo(bx-52,by-6);cx.lineTo(bx-40,by-6);cx.bezierCurveTo(bx-35,by-6,bx-28,by-30,bx-18,by-30);cx.lineTo(bx+18,by-30);cx.bezierCurveTo(bx+28,by-30,bx+35,by-6,bx+40,by-6);cx.lineTo(bx+52,by-6);cx.lineTo(bx+55,by+4);cx.lineTo(bx-55,by+4);cx.closePath();cx.fill();
  cx.fillStyle='#6B0000';cx.beginPath();cx.moveTo(bx-52,by-6);cx.lineTo(bx-55,by+4);cx.lineTo(bx+55,by+4);cx.lineTo(bx+52,by-6);cx.closePath();cx.fill();
  cx.fillStyle='rgba(180,235,255,0.65)';cx.beginPath();cx.moveTo(bx-16,by-28);cx.lineTo(bx+16,by-28);cx.bezierCurveTo(bx+24,by-28,bx+30,by-12,bx+32,by-8);cx.lineTo(bx-32,by-8);cx.bezierCurveTo(bx-30,by-12,bx-24,by-28,bx-16,by-28);cx.closePath();cx.fill();
  cx.fillStyle='#222';cx.beginPath();cx.roundRect(bx-55,by+4,110,8,3);cx.fill();
  [{x:bx-38,y:by+12,r:12},{x:bx+38,y:by+12,r:12},{x:bx-34,y:by+6,r:10},{x:bx+34,y:by+6,r:10}].forEach(({x,y,r})=>{
    cx.fillStyle='#111';cx.beginPath();cx.ellipse(x,y,r,r*0.38,0,0,Math.PI*2);cx.fill();
    for(let s=0;s<5;s++){const a=s*Math.PI*2/5+(fc*0.05);cx.strokeStyle='#4a4a4a';cx.lineWidth=1;cx.beginPath();cx.moveTo(x+Math.cos(a)*r*0.12,y+Math.sin(a)*r*0.05);cx.lineTo(x+Math.cos(a)*r*0.52,y+Math.sin(a)*r*0.2);cx.stroke();}
  });
  cx.fillStyle='#ffff66';cx.beginPath();cx.ellipse(bx-46,by-7,7,3.5,0,0,Math.PI*2);cx.fill();cx.beginPath();cx.ellipse(bx+46,by-7,7,3.5,0,0,Math.PI*2);cx.fill();
  cx.fillStyle='#cc0000';cx.fillRect(bx-52,by-9,10,4);cx.fillRect(bx+42,by-9,10,4);
  cx.fillStyle='#444';cx.fillRect(bx+34,by-33,18,4);cx.fillRect(bx+32,by-34,4,7);
  cx.restore();
}

let frameN=0;
function frame(){
  if(!paused){
    const s=spd(); roadT=(roadT+s*0.018)%1;
    if(!sign){nxt--;if(nxt<=0)spawnSign();}
    else{
      sDist-=s*5.5;
      const raw=sDist+(Math.random()-0.5)*10;
      const sm=kalman(raw);
      const ttc=kV<-0.3?Math.abs(sm/(kV*30)):null;
      if(fc%8===0){
        const rawConf=Math.round(68+Math.random()*25);
        const smoothConf=Math.round(75+Math.random()*18);
        conf=smoothConf;
        pushConfidence(rawConf,smoothConf);
      }
      const estSpeed=Math.round(Math.abs(kV)*30*0.036*700/Math.max(sm,1)*100);
      simSpeed=Math.min(120,estSpeed);
      document.getElementById('hd').textContent=Math.round(sm);
      document.getElementById('hs').textContent=sign.name;
      document.getElementById('hc2').textContent=conf;
      document.getElementById('hspd').textContent=simSpeed;
      document.getElementById('spd-val').textContent=simSpeed;
      if(ttc!==null){
        const pct=Math.min(100,~~((1-ttc/5)*100));
        const col=ttc<1.5?'#e74c3c':ttc<2.5?'#f39c12':'#27ae60';
        document.getElementById('ttc-b').style.width=pct+'%';
        document.getElementById('ttc-b').style.background=col;
        document.getElementById('ttc-v').textContent=ttc.toFixed(1)+'s';
      }
      if(sm<340&&lastA>340){addLog('[KALMAN] ID#'+simTrackId+' '+sign.name+' danger zone — '+Math.round(sm)+'cm | '+simSpeed+'km/h','a');alarm('WARNING: '+sign.name+' AHEAD — '+Math.round(sm)+'cm | '+simSpeed+'km/h',false);}
      if((sm<165||forceB)&&lastA>165){
        const br=forceB||sm<130;
        const sev=sm<130?'CRITICAL':'WARNING';
        addCard({sign:sign.name,dist:sm,ttc,conf,speed:simSpeed,breached:br,severity:sev,track_id:simTrackId});
        addLog('[KAFKA→'+(br?'fleet_hr':'maps_api')+'] ID#'+simTrackId+' '+sign.name+' BREACH='+br,'b');
        if(br)alarm('BRAKE NOW — '+sign.name+' ID#'+simTrackId+' — TTC:'+(ttc?ttc.toFixed(1):'?')+'s',true);
        forceB=false;
      }
      lastA=sm;
      if(sDist<-100){
        addLog('[SORT] ID#'+simTrackId+' lost — track ended');
        sign=null;lastA=9999;nxt=55;
        document.getElementById('ttc-b').style.width='0%';
        document.getElementById('ttc-v').textContent='—';
        document.getElementById('hs').textContent='SCANNING';
        document.getElementById('hd').textContent='—';
        document.getElementById('hspd').textContent='—';
      }
    }
    fc++;frameN++;
  }
  cx.clearRect(0,0,W,H);sky();road();
  if(sign)drawSign(Math.max(0,sDist));
  porsche();
  requestAnimationFrame(frame);
}

if(!VIDEO_MODE){
  document.getElementById('sp').oninput=function(){document.getElementById('sp-o').textContent=this.value+'x';};
  document.getElementById('bp').onclick=function(){paused=!paused;this.textContent=paused?'Resume':'Pause';};
  document.getElementById('bn').onclick=()=>{sign=null;lastA=9999;nxt=0;};
  document.getElementById('bb').onclick=()=>{forceB=true;addLog('[DEMO] Forcing breach!','b');};
}

const socket=io();
socket.on('alert',function(d){
  addCard({
    sign:d.event_type, dist:d.distance_cm, ttc:d.ttc_seconds, conf:d.confidence,
    speed:d.speed_kmh||0, breached:d.breached, severity:d.severity||'WARNING',
    track_id:d.track_id, proof:d.zk_proof, verified:d.verified
  });
  if(d.track_id!==null&&d.track_id!==undefined) updateTrackPills(d.track_id, d.event_type);
  const proofTag=(d.zk_proof||'').substring(0,16);
  if(d.verified){
    addLog('[KAFKA LIVE] '+d.event_type+' ID#'+d.track_id+' '+proofTag+'... VERIFIED',d.breached?'b':'a');
  } else {
    addLog('[KAFKA LIVE] '+d.event_type+' ID#'+d.track_id+' PROOF INVALID — REJECTED','b');
  }
  // Only act on alerts whose proof checks out; an unverified alert may be forged.
  if(d.breached && d.verified) alarm('BRAKE NOW — '+d.event_type,true);
  if(d.confidence) pushConfidence(Math.round(d.confidence), d.confidence);

  // In video mode the HUD is driven entirely by real pipeline output.
  if(VIDEO_MODE){
    if(d.distance_cm!=null) document.getElementById('hd').textContent=Math.round(d.distance_cm);
    document.getElementById('hs').textContent=d.event_type;
    if(d.confidence!=null) document.getElementById('hc2').textContent=Math.round(d.confidence);
    if(d.speed_kmh!=null){
      document.getElementById('hspd').textContent=Math.round(d.speed_kmh);
      document.getElementById('spd-val').textContent=Math.round(d.speed_kmh);
    }
    if(d.ttc_seconds!=null){
      const ttc=d.ttc_seconds;
      const pct=Math.max(0,Math.min(100,~~((1-ttc/5)*100)));
      const col=ttc<1.5?'#e74c3c':ttc<2.5?'#f39c12':'#27ae60';
      document.getElementById('ttc-b').style.width=pct+'%';
      document.getElementById('ttc-b').style.background=col;
      document.getElementById('ttc-v').textContent=ttc.toFixed(1)+'s';
    }
  }
});

if(VIDEO_MODE){
  addLog('[VIDEO] Real footage source attached.');
  // Poll worker telemetry so the operator can see throughput and track count.
  setInterval(async ()=>{
    try{
      const r=await fetch('/stats'); const s=await r.json();
      if(!s.worker) return;
      document.getElementById('worker-stats').textContent =
        s.worker.frames+' frames · '+s.worker.fps+' FPS · '+
        s.worker.tracks_active+' tracks'+(s.worker.loops?' · loop '+s.worker.loops:'');
    }catch(e){}
  }, 1000);
} else {
  nxt=30; frame();
}
</script>
</body>
</html>
"""

def verify_proof(camera_id, timestamp, received_proof) -> bool:
    """Constant-time check that an alert was signed with our shared secret."""
    return verify_tamper_proof(camera_id, timestamp, received_proof, ZK_SECRET_KEY)


def handle_message(raw: bytes) -> dict | None:
    """Decode, verify and broadcast one Kafka message."""
    payload = json.loads(raw.decode("utf-8"))

    required = ("location", "timestamp", "zk_proof")
    if any(field not in payload for field in required):
        log.warning("Discarding malformed alert missing %s", required)
        return None

    payload["verified"] = verify_proof(
        payload["location"], payload["timestamp"], payload["zk_proof"]
    )

    STATS["received"] += 1
    if payload["verified"]:
        STATS["verified"] += 1
    else:
        STATS["rejected"] += 1
        log.warning(
            "TAMPERED alert rejected: %s from %s",
            payload.get("event_type"), payload.get("location"),
        )

    socketio.emit("alert", payload)
    return payload


def kafka_listener() -> None:
    try:
        from confluent_kafka import Consumer
    except ImportError:
        log.error("confluent_kafka not installed - dashboard will show simulation only")
        return

    consumer = Consumer({
        "bootstrap.servers": KAFKA_BOOTSTRAP_SERVERS,
        "group.id": "vision_zero_adas_dashboard",
        "auto.offset.reset": "latest",
    })
    consumer.subscribe(DASHBOARD_TOPICS)
    log.info("Subscribed to %s", ", ".join(DASHBOARD_TOPICS))

    while True:
        msg = consumer.poll(timeout=0.5)
        if msg is None:
            continue
        if msg.error():
            log.debug("Kafka: %s", msg.error())
            continue
        try:
            handle_message(msg.value())
        except json.JSONDecodeError:
            log.warning("Discarding non-JSON message")
        except Exception as exc:
            log.warning("Error handling alert: %s", exc)


@app.route('/')
def index():
    return render_template_string(
        DASHBOARD_HTML,
        video_mode=VIDEO_WORKER is not None,
        video_name=VIDEO_NAME,
    )


@app.route('/video_feed')
def video_feed():
    """MJPEG stream of annotated frames from the live pipeline."""
    if VIDEO_WORKER is None:
        return "No video source attached", 404
    return Response(
        VIDEO_WORKER.mjpeg_stream(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
    )


@app.route('/healthz')
def healthz():
    """Liveness probe plus verification counters."""
    return jsonify({"status": "ok", **STATS})


@app.route('/stats')
def stats():
    payload = {"verification": STATS}
    if VIDEO_WORKER is not None:
        payload["worker"] = VIDEO_WORKER.stats
    return jsonify(payload)


def emit_local_alert(payload: dict) -> None:
    """Alerts produced in-process by the video worker.

    They are signed and verified exactly like alerts arriving over Kafka, so
    the dashboard's verification counters stay meaningful.
    """
    STATS["received"] += 1
    if payload.get("verified"):
        STATS["verified"] += 1
    else:
        STATS["rejected"] += 1
    socketio.emit("alert", payload)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="VISION-ZERO live dashboard")
    parser.add_argument(
        "--video", default=os.getenv("VIDEO_SOURCE"),
        help="Video file, RTSP URL, or camera index to run the pipeline on. "
             "Without this the dashboard shows the built-in simulator.",
    )
    parser.add_argument("--model", default=None, help="Override MODEL_PATH")
    parser.add_argument("--no-loop", action="store_true", help="Stop at end of video")
    parser.add_argument("--no-kafka", action="store_true", help="Skip the Kafka consumer")
    parser.add_argument("--port", type=int, default=DASHBOARD_PORT)
    parser.add_argument("--log-level", default=None)
    return parser.parse_args()


if __name__ == '__main__':
    args = parse_args()
    configure_logging(args.log_level)

    if args.video:
        from src.video_worker import VideoWorker

        source = int(args.video) if str(args.video).isdigit() else args.video
        VIDEO_NAME = os.path.basename(str(args.video))
        VIDEO_WORKER = VideoWorker(
            source=source,
            on_alert=emit_local_alert,
            loop=not args.no_loop,
            model_path=args.model,
        )
        VIDEO_WORKER.start()
        log.info("Video mode: %s", args.video)

    if not args.no_kafka:
        threading.Thread(target=kafka_listener, daemon=True).start()

    log.info("Dashboard running at http://localhost:%d", args.port)
    try:
        socketio.run(app, host=DASHBOARD_HOST, port=args.port, debug=False,
                     allow_unsafe_werkzeug=True)
    finally:
        if VIDEO_WORKER is not None:
            VIDEO_WORKER.stop()
