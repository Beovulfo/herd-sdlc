"""ASCII and HTML visualisation of routes."""
from __future__ import annotations
import json

_SYM = "123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


def ascii_route(store, trace):
    marks = {c: "·" for c in trace.path}
    for k, (idx, prod) in enumerate(sorted(trace.picks.items())):
        marks[trace.path[idx]] = _SYM[k % len(_SYM)]
    for p in trace.picks.values():
        i = store.cell(p.x, p.y)
        if store.blocked[i]:
            marks[i] = "o"
    marks[trace.path[0]], marks[trace.path[-1]] = "S", "C"
    return store.render(marks)


def html_replay(store, opt, base, walk_speed, pick_time, path):
    def pack(t):
        return {"name": t.name, "path": [store.xy(c) for c in t.path],
                "picks": {str(i): f"{p.id}:{p.name}" for i, p in t.picks.items()}}
    data = {"rows": store.rows, "cell": store.cell_m, "speed": walk_speed, "pick": pick_time,
            "routes": [pack(opt), pack(base)], "n": opt.n_items,
            "products": [[p.x, p.y] for p in {p.id: p for t in (opt,) for p in t.picks.values()}.values()]}
    with open(path, "w") as f:
        f.write(_HTML.replace("__DATA__", json.dumps(data)))


_HTML = """<!doctype html><meta charset=utf-8><title>Route replay</title>
<style>body{font:14px system-ui;margin:12px}canvas{border:1px solid #888;max-width:100%}
.k{display:inline-block;margin-right:28px;vertical-align:top}b{font-size:20px}
.o{color:#1a6fd4}.l{color:#d46a1a}</style>
<div><button id=pp>pause</button> speed x<input id=sp type=range min=1 max=300 value=40>
<span id=spv></span> <button id=rs>restart</button></div>
<div id=kp style="margin:8px 0"></div><canvas id=cv></canvas><pre id=log style="height:90px;overflow:auto"></pre>
<script>
const D=__DATA__, Z=Math.max(2,Math.min(14,Math.floor(1100/Math.max(D.rows[0].length,1))));
const cv=document.getElementById('cv'),cx=cv.getContext('2d');
cv.width=D.rows[0].length*Z;cv.height=D.rows.length*Z;
const col=['#1a6fd4','#d46a1a'];
// per-route timeline: [t,dist,stepIndex,picked]
const TL=D.routes.map(r=>{let t=0,d=0,n=0,f=[[0,0,0,0,'']];
 r.path.forEach((c,i)=>{if(i>0){t+=D.cell/D.speed;d+=D.cell;f.push([t,d,i,n,''])}
  if(r.picks[i]){n++;t+=D.pick;f.push([t,d,i,n,'picked '+r.picks[i]])}});return f});
let T=0,paused=false,last=performance.now(),logged=[0,0];
function at(k,t){const f=TL[k];let lo=0,hi=f.length-1;while(lo<hi){const m=(lo+hi+1)>>1;f[m][0]<=t?lo=m:hi=m-1}return f[lo]}
function draw(){cx.clearRect(0,0,cv.width,cv.height);
 D.rows.forEach((r,y)=>{for(let x=0;x<r.length;x++){const c=r[x];if(c==='#'){cx.fillStyle='#bbb';cx.fillRect(x*Z,y*Z,Z,Z)}
  else if(c==='S'||c==='C'){cx.fillStyle='#2a2';cx.fillRect(x*Z,y*Z,Z,Z)}}});
 cx.fillStyle='#c22';D.products.forEach(p=>cx.fillRect(p[0]*Z+Z/4,p[1]*Z+Z/4,Z/2,Z/2));
 D.routes.forEach((r,k)=>{const s=at(k,T);cx.strokeStyle=col[k];cx.globalAlpha=.55;cx.lineWidth=Math.max(1,Z/4);cx.beginPath();
  r.path.slice(0,s[2]+1).forEach((p,i)=>{const X=p[0]*Z+Z/2,Y=p[1]*Z+Z/2;i?cx.lineTo(X,Y):cx.moveTo(X,Y)});cx.stroke();cx.globalAlpha=1;
  const p=r.path[s[2]];cx.fillStyle=col[k];cx.beginPath();cx.arc(p[0]*Z+Z/2,p[1]*Z+Z/2,Math.max(3,Z/1.5),0,7);cx.fill()});
 document.getElementById('kp').innerHTML=D.routes.map((r,k)=>{const s=at(k,T),m=Math.floor(s[0]/60),sec=Math.floor(s[0]%60);
  return `<div class=k><span class=${k?'l':'o'}><b>${r.name}</b></span><br>time ${String(m).padStart(2,'0')}:${String(sec).padStart(2,'0')}
  <br>distance ${s[1].toFixed(0)} m<br>items ${s[3]}/${D.n}</div>`}).join('');
 D.routes.forEach((r,k)=>{const f=TL[k];for(const e of f){if(e[4]&&e[0]<=T&&e[0]>=logged[k]){document.getElementById('log').textContent+=`${(e[0]/60).toFixed(1)}min ${r.name}: ${e[4]}\\n`;logged[k]=e[0]+1e-9}}})}
function tick(n){const dt=(n-last)/1000;last=n;if(!paused){T+=dt*document.getElementById('sp').value;}
 document.getElementById('spv').textContent=document.getElementById('sp').value;draw();requestAnimationFrame(tick)}
document.getElementById('pp').onclick=e=>{paused=!paused;e.target.textContent=paused?'play':'pause'};
document.getElementById('rs').onclick=()=>{T=0;logged=[0,0];document.getElementById('log').textContent=''};
requestAnimationFrame(tick);
</script>"""
