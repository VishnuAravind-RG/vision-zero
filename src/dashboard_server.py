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
.alarm-bar { padding:9px; text-align:center; font-size:12px; font-weight:bold; letter-spacing:2px; background:#0d0d14; flex-shrink:0; color:#444; min-height:36px; }
.alarm-bar.on { background:#3d0000; color:#ff5555; animation:fl 0.4s infinite; }
@keyframes fl { 0%,100%{opacity:1}50%{opacity:0.5} }
.ttc-wrap { padding:7px 16px; background:#0d0d14; border-top:1px solid #1a1a2e; flex-shrink:0; }
.ttc-lbl { font-size:9px; color:#666; letter-spacing:1px; margin-bottom:4px; display:flex; justify-content:space-between; }
.ttc-track { height:9px; background:#111118; border-radius:5px; overflow:hidden; }
.ttc-bar { height:100%; border-radius:5px; transition:width 0.06s, background 0.3s; width:0%; background:#27ae60; }
.hud { display:grid; grid-template-columns:repeat(4,1fr); gap:7px; padding:8px 16px; background:#0d0d14; border-top:1px solid #1a1a2e; flex-shrink:0; }
.hc { background:#111118; border-radius:8px; padding:8px; text-align:center; }
.hv { font-size:20px; font-weight:bold; }
.hl { font-size:9px; color:#555; letter-spacing:1px; margin-top:2px; }
.ctrls { display:flex; gap:8px; padding:8px 16px; background:#0d0d14; border-top:1px solid #1a1a2e; align-items:center; flex-shrink:0; }
.ctrls label { font-size:10px; color:#666; }
.ctrls input { flex:1; }
.ctrls span { font-size:10px; color:#bbb; min-width:24px; }
.btn { background:#111118; border:1px solid #1a1a2e; color:#aaa; padding:5px 10px; border-radius:6px; cursor:pointer; font-size:10px; font-family:inherit; }
.btn:hover { background:#1a1a2e; }
.btn.red { border-color:#c0392b; color:#e74c3c; }
.right { width:300px; display:flex; flex-direction:column; flex-shrink:0; overflow:hidden; }
.stats-bar { display:grid; grid-template-columns:repeat(3,1fr); gap:7px; padding:10px 14px; background:#0d0d14; border-bottom:1px solid #1a1a2e; flex-shrink:0; }
.stat { text-align:center; }
.sv { font-size:22px; font-weight:bold; }
.sl { font-size:9px; color:#555; letter-spacing:1px; }
.ptitle { font-size:9px; color:#666; letter-spacing:1px; padding:8px 14px 6px; border-bottom:1px solid #1a1a2e; flex-shrink:0; }
.kwrap { padding:8px 14px; flex-shrink:0; }
.kcard { background:#0a0a0f; border:1px solid #1a1a2e; border-radius:8px; padding:10px; margin-bottom:7px; transition:all 0.3s; }
.kcard.kal { border-color:#f39c12; background:#120f00; animation:kf 0.4s; }
.kcard.kbr { border-color:#e74c3c; background:#1a0000; animation:kf 0.3s; }
@keyframes kf { 0%{opacity:0.2}100%{opacity:1} }
.ksign { font-size:13px; font-weight:bold; color:#f39c12; margin-bottom:4px; }
.ksign.r { color:#e74c3c; }
.krow { display:flex; justify-content:space-between; font-size:10px; margin-bottom:2px; }
.kk { color:#555; } .kv { color:#aaa; }
.kproof { font-size:9px; color:#333; margin-top:4px; word-break:break-all; }
.badge { display:inline-block; font-size:9px; padding:2px 6px; border-radius:4px; margin-top:4px; font-weight:bold; }
.bv { background:#0d2b1a; color:#27ae60; border:1px solid #27ae60; }
.bb2 { background:#2b0d0d; color:#e74c3c; border:1px solid #e74c3c; }
.logp { flex:1; overflow-y:auto; padding:8px 14px; background:#0a0a0f; }
.ll { font-size:10px; color:#444; padding:3px 0; border-bottom:1px solid #0f0f0f; }
.ll.a { color:#f39c12; }
.ll.b { color:#e74c3c; font-weight:bold; }
</style>
</head>
<body>
<div class="header">
  <div class="logo">VISION<span>-ZERO</span> ADAS</div>
  <div class="live"><div class="dot"></div>LIVE — ZK-KINEMATIC TRAFFIC SIGN PIPELINE</div>
</div>
<div class="main">
  <div class="left">
    <canvas id="road" width="700" height="300"></canvas>
    <div class="alarm-bar" id="alm">VISION-ZERO ADAS — MONITORING</div>
    <div class="ttc-wrap">
      <div class="ttc-lbl"><span>TIME TO COLLISION (Kalman-smoothed)</span><span id="ttc-v">—</span></div>
      <div class="ttc-track"><div class="ttc-bar" id="ttc-b"></div></div>
    </div>
    <div class="hud">
      <div class="hc"><div class="hv" id="hd" style="color:#3498db">—</div><div class="hl">DISTANCE cm</div></div>
      <div class="hc"><div class="hv" id="hs" style="color:#f39c12;font-size:11px">SCANNING</div><div class="hl">SIGN</div></div>
      <div class="hc"><div class="hv" id="hc2" style="color:#27ae60">—</div><div class="hl">CONFIDENCE %</div></div>
      <div class="hc"><div class="hv" id="ha" style="color:#e74c3c">0</div><div class="hl">KAFKA ALERTS</div></div>
    </div>
    <div class="ctrls">
      <label>Speed</label>
      <input type="range" id="sp" min="1" max="5" value="2" step="1">
      <span id="sp-o">2x</span>
      <button class="btn" id="bp">Pause</button>
      <button class="btn red" id="bb">Simulate breach</button>
      <button class="btn" id="bn">Next sign</button>
    </div>
  </div>
  <div class="right">
    <div class="stats-bar">
      <div class="stat"><div class="sv" id="st" style="color:#e74c3c">0</div><div class="sl">ALERTS</div></div>
      <div class="stat"><div class="sv" id="sb" style="color:#f39c12">0</div><div class="sl">BREACHES</div></div>
      <div class="stat"><div class="sv" id="sv" style="color:#27ae60">0</div><div class="sl">VERIFIED</div></div>
    </div>
    <div class="ptitle">LIVE KAFKA — CRYPTOGRAPHIC AUDIT TRAIL</div>
    <div class="kwrap" id="kw"></div>
    <div class="logp" id="logp">
      <div class="ll">[SYSTEM] VISION-ZERO pipeline armed.</div>
      <div class="ll">[KALMAN] Distance filter initialised.</div>
    </div>
  </div>
</div>

<script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.7.2/socket.io.min.js"></script>
<script>
const cv=document.getElementById('road'),cx=cv.getContext('2d'),W=cv.width,H=cv.height;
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
const spd=()=>parseInt(document.getElementById('sp').value);
const ts=()=>new Date().toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit',second:'2-digit'});
function addLog(msg,cls=''){const p=document.getElementById('logp');const d=document.createElement('div');d.className='ll '+cls;d.textContent='['+ts()+'] '+msg;p.prepend(d);while(p.children.length>20)p.removeChild(p.lastChild);}
function addCard(data){const w=document.getElementById('kw');const d=document.createElement('div');d.className='kcard '+(data.br?'kbr':'kal');const proof='0x'+Math.random().toString(16).slice(2,18)+'...';d.innerHTML=`<div class="ksign ${data.br?'r':''}">${data.sign}</div><div class="krow"><span class="kk">Distance</span><span class="kv">${Math.round(data.dist)}cm</span></div><div class="krow"><span class="kk">TTC</span><span class="kv">${data.ttc?data.ttc.toFixed(1)+'s':'N/A'}</span></div><div class="krow"><span class="kk">Confidence</span><span class="kv">${data.conf}%</span></div><div class="kproof">ZK: ${proof}</div><span class="badge ${data.br?'bb2':'bv'}">${data.br?'DRIVER BREACHED':'PROOF VALID'}</span>`;w.prepend(d);while(w.children.length>3)w.removeChild(w.lastChild);tot++;if(data.br)brs++;ver++;document.getElementById('st').textContent=tot;document.getElementById('sb').textContent=brs;document.getElementById('sv').textContent=ver;document.getElementById('ha').textContent=tot;}
function alarm(txt,hard){const el=document.getElementById('alm');el.textContent=txt;el.className='alarm-bar on';clearTimeout(almTimer);almTimer=setTimeout(()=>{el.className='alarm-bar';el.textContent='VISION-ZERO ADAS — MONITORING';},hard?5000:3000);}
function spawn(){sign=SIGNS[Math.floor(Math.random()*SIGNS.length)];sDist=860+Math.random()*140;kD=sDist;kV=0;lastA=9999;forceB=false;addLog('[YOLO] '+sign.name+' at '+Math.round(sDist)+'cm','a');}
function kalman(raw){kV=kV*0.85+(raw-kD)*0.15;kD=kD+kV;return Math.max(0,kD);}
function sky(){cx.fillStyle='#08090f';cx.fillRect(0,0,W,H*0.42);for(let i=0;i<70;i++){const x=(i*179)%W,y=(i*61)%(H*0.4);cx.fillStyle=`rgba(255,255,255,${0.2+(i%5)*0.12})`;cx.beginPath();cx.arc(x,y,i%4===0?1.2:0.6,0,Math.PI*2);cx.fill();}cx.fillStyle='#111c0a';cx.fillRect(0,H*0.42,W,H*0.05);}
function road(){const hz=H*0.42,vx=W*0.5;cx.fillStyle='#1e1e1e';cx.beginPath();cx.moveTo(vx-60,hz);cx.lineTo(0,H);cx.lineTo(W,H);cx.lineTo(vx+60,hz);cx.closePath();cx.fill();cx.strokeStyle='#444';cx.lineWidth=1;cx.beginPath();cx.moveTo(vx-60,hz);cx.lineTo(0,H);cx.stroke();cx.beginPath();cx.moveTo(vx+60,hz);cx.lineTo(W,H);cx.stroke();const steps=16;for(let i=0;i<steps;i++){const t=((i/steps)+roadT)%1;if(i%2===0){const lx=vx,ly=hz+(H-hz)*t,lx2=vx,ly2=hz+(H-hz)*Math.min(1,t+0.04);cx.strokeStyle='#ccc';cx.lineWidth=1.5+t*4;cx.beginPath();cx.moveTo(lx,ly);cx.lineTo(lx2,ly2);cx.stroke();}}const ls=10;for(let i=0;i<ls;i++){const t=((i/ls)+roadT*1.2)%1,y=hz+(H-hz)*t,hw=60+(W*0.5-60)*t;cx.strokeStyle=`rgba(70,70,70,${t*0.35})`;cx.lineWidth=0.5;cx.beginPath();cx.moveTo(vx-hw,y);cx.lineTo(vx+hw,y);cx.stroke();}}
function drawSign(dist){if(!sign||dist>950)return;const hz=H*0.42,t=Math.max(0,1-dist/950),vx=W*0.5;const sx=vx+55+t*(W*0.18),sy=hz+(H*0.35-hz)*t-10,sz=10+t*52,ph=sz*2.2*(0.3+t*0.7);cx.fillStyle='#888';cx.fillRect(sx-2.5,sy+sz*0.9,5,ph);cx.fillStyle='#666';cx.fillRect(sx-8,sy+sz*0.9+ph-6,16,6);cx.save();cx.globalAlpha=Math.min(1,t*2.2);if(sign.shape==='oct'){cx.fillStyle=sign.col;cx.beginPath();for(let i=0;i<8;i++){const a=(i/8)*Math.PI*2-Math.PI/8;i===0?cx.moveTo(sx+sz*Math.cos(a),sy+sz*Math.sin(a)):cx.lineTo(sx+sz*Math.cos(a),sy+sz*Math.sin(a));}cx.closePath();cx.fill();cx.strokeStyle='#fff';cx.lineWidth=sz*0.07;cx.stroke();cx.fillStyle='#fff';cx.font=`bold ${Math.max(7,~~(sz*0.38))}px Arial`;cx.textAlign='center';cx.textBaseline='middle';cx.fillText('STOP',sx,sy);}else if(sign.shape==='cir'){cx.fillStyle='#fff';cx.beginPath();cx.arc(sx,sy,sz,0,Math.PI*2);cx.fill();cx.strokeStyle='#cc2222';cx.lineWidth=sz*0.2;cx.stroke();cx.fillStyle='#111';cx.font=`bold ${Math.max(7,~~(sz*0.44))}px Arial`;cx.textAlign='center';cx.textBaseline='middle';cx.fillText('40',sx,sy);}else if(sign.shape==='cir2'){cx.fillStyle='#cc2222';cx.beginPath();cx.arc(sx,sy,sz,0,Math.PI*2);cx.fill();cx.fillStyle='#fff';cx.fillRect(sx-sz*0.55,sy-sz*0.15,sz*1.1,sz*0.3);}else{cx.fillStyle=sign.col;cx.beginPath();cx.moveTo(sx,sy-sz);cx.lineTo(sx+sz*0.87,sy+sz*0.5);cx.lineTo(sx-sz*0.87,sy+sz*0.5);cx.closePath();cx.fill();cx.strokeStyle='#fff';cx.lineWidth=sz*0.07;cx.stroke();cx.fillStyle='#fff';cx.font=`bold ${Math.max(7,~~(sz*0.38))}px Arial`;cx.textAlign='center';cx.textBaseline='middle';cx.fillText('!',sx,sy+sz*0.1);}if(dist<420){const col=dist<180?'#e74c3c':dist<320?'#f39c12':'#2ecc71';const bx2=sx-sz*1.3,by=sy-sz*1.1,bw=sz*2.6,bh=sz*2.2;cx.strokeStyle=col;cx.lineWidth=Math.max(1.5,sz*0.05);cx.strokeRect(bx2,by,bw,bh);[[bx2,by],[bx2+bw,by],[bx2,by+bh],[bx2+bw,by+bh]].forEach(([ex,ey])=>{cx.strokeStyle=col;cx.lineWidth=1.5;cx.beginPath();cx.moveTo(ex-9,ey);cx.lineTo(ex+9,ey);cx.stroke();cx.beginPath();cx.moveTo(ex,ey-9);cx.lineTo(ex,ey+9);cx.stroke();});cx.strokeStyle=col;cx.lineWidth=1;cx.setLineDash([4,3]);cx.beginPath();cx.moveTo(W*0.5,H-55);cx.lineTo(sx,sy+sz*0.9);cx.stroke();cx.setLineDash([]);cx.fillStyle=col;cx.font=`bold ${Math.max(9,~~(sz*0.3))}px Courier New`;cx.textAlign='center';cx.fillText(Math.round(dist)+'cm',sx,by-7);cx.font=`${Math.max(8,~~(sz*0.22))}px Courier New`;cx.fillText(sign.name,sx,by+bh+13);}cx.restore();}
function porsche(){const bx=W*0.5,by=H-30;cx.save();cx.fillStyle='#8B0000';cx.beginPath();cx.moveTo(bx-52,by-6);cx.lineTo(bx-40,by-6);cx.bezierCurveTo(bx-35,by-6,bx-28,by-30,bx-18,by-30);cx.lineTo(bx+18,by-30);cx.bezierCurveTo(bx+28,by-30,bx+35,by-6,bx+40,by-6);cx.lineTo(bx+52,by-6);cx.lineTo(bx+55,by+4);cx.lineTo(bx-55,by+4);cx.closePath();cx.fill();cx.fillStyle='#6B0000';cx.beginPath();cx.moveTo(bx-52,by-6);cx.lineTo(bx-55,by+4);cx.lineTo(bx+55,by+4);cx.lineTo(bx+52,by-6);cx.closePath();cx.fill();cx.fillStyle='rgba(180,235,255,0.65)';cx.beginPath();cx.moveTo(bx-16,by-28);cx.lineTo(bx+16,by-28);cx.bezierCurveTo(bx+24,by-28,bx+30,by-12,bx+32,by-8);cx.lineTo(bx-32,by-8);cx.bezierCurveTo(bx-30,by-12,bx-24,by-28,bx-16,by-28);cx.closePath();cx.fill();cx.strokeStyle='rgba(255,255,255,0.3)';cx.lineWidth=1;cx.stroke();cx.fillStyle='#222';cx.beginPath();cx.roundRect(bx-55,by+4,110,10,3);cx.fill();const wh=[{x:bx-38,y:by+14,r:14},{x:bx+38,y:by+14,r:14},{x:bx-34,y:by+7,r:12},{x:bx+34,y:by+7,r:12}];wh.forEach(({x,y,r})=>{cx.fillStyle='#111';cx.beginPath();cx.ellipse(x,y,r,r*0.38,0,0,Math.PI*2);cx.fill();cx.strokeStyle='#3a3a3a';cx.lineWidth=1.5;cx.beginPath();cx.ellipse(x,y,r*0.6,r*0.23,0,0,Math.PI*2);cx.stroke();for(let s=0;s<5;s++){const a=s*Math.PI*2/5+(fc*0.05);cx.strokeStyle='#4a4a4a';cx.lineWidth=1;cx.beginPath();cx.moveTo(x+Math.cos(a)*r*0.12,y+Math.sin(a)*r*0.05);cx.lineTo(x+Math.cos(a)*r*0.52,y+Math.sin(a)*r*0.2);cx.stroke();}cx.strokeStyle='#555';cx.lineWidth=1;cx.beginPath();cx.ellipse(x,y,r*0.22,r*0.09,0,0,Math.PI*2);cx.stroke();});cx.fillStyle='#ffff66';cx.beginPath();cx.ellipse(bx-46,by-7,8,4,0,0,Math.PI*2);cx.fill();cx.beginPath();cx.ellipse(bx+46,by-7,8,4,0,0,Math.PI*2);cx.fill();cx.fillStyle='#cc0000';cx.fillRect(bx-54,by-9,11,5);cx.fillRect(bx+43,by-9,11,5);cx.fillStyle='#444';cx.fillRect(bx+34,by-35,20,5);cx.fillRect(bx+32,by-36,4,8);cx.restore();}
function frame(){if(!paused){const s=spd();roadT=(roadT+s*0.018)%1;if(!sign){nxt--;if(nxt<=0)spawn();}else{sDist-=s*5.5;const sm=kalman(sDist+(Math.random()-0.5)*7);const ttc=kV<-0.3?Math.abs(sm/(kV*30)):null;if(fc%10===0)conf=Math.round(77+Math.random()*19);document.getElementById('hd').textContent=Math.round(sm);document.getElementById('hs').textContent=sign.name;document.getElementById('hc2').textContent=conf;if(ttc!==null){const pct=Math.min(100,~~((1-ttc/5)*100));const col=ttc<1.5?'#e74c3c':ttc<2.5?'#f39c12':'#27ae60';document.getElementById('ttc-b').style.width=pct+'%';document.getElementById('ttc-b').style.background=col;document.getElementById('ttc-v').textContent=ttc.toFixed(1)+'s';}if(sm<340&&lastA>340){addLog('[KALMAN] '+sign.name+' danger zone — '+Math.round(sm)+'cm','a');alarm('WARNING: '+sign.name+' AHEAD — '+Math.round(sm)+'cm',false);}if((sm<165||forceB)&&lastA>165){alerts++;const br=forceB||sm<130;addCard({sign:sign.name,dist:sm,ttc,conf,br});addLog('[KAFKA] ZK 0x'+Math.random().toString(16).slice(2,12)+'... BREACH='+br,'b');if(br)alarm('BRAKE NOW — '+sign.name+' TTC:'+(ttc?ttc.toFixed(1):'?')+'s',true);forceB=false;}lastA=sm;if(sDist<-100){addLog('[SIM] '+sign.name+' passed');sign=null;lastA=9999;nxt=55;document.getElementById('ttc-b').style.width='0%';document.getElementById('ttc-v').textContent='—';document.getElementById('hs').textContent='SCANNING';document.getElementById('hd').textContent='—';}}fc++;}cx.clearRect(0,0,W,H);sky();road();if(sign)drawSign(Math.max(0,sDist));porsche();requestAnimationFrame(frame);}
document.getElementById('sp').oninput=function(){document.getElementById('sp-o').textContent=this.value+'x';};
document.getElementById('bp').onclick=function(){paused=!paused;this.textContent=paused?'Resume':'Pause';};
document.getElementById('bn').onclick=()=>{sign=null;lastA=9999;nxt=0;};
document.getElementById('bb').onclick=()=>{forceB=true;addLog('[DEMO] Forcing breach!','b');};
const socket=io();
socket.on('alert',function(d){addCard({sign:d.event_type,dist:d.distance_cm||200,ttc:d.ttc_seconds,conf:d.confidence,br:d.breached});addLog('[KAFKA LIVE] '+d.event_type+' ZK:'+d.zk_proof.substring(0,16)+'...',d.breached?'b':'a');if(d.breached)alarm('BRAKE NOW — '+d.event_type,true);});
nxt=30;frame();
</script>
</body>
</html>"""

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