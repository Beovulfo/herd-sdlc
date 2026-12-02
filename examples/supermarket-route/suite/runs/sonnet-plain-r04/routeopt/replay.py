"""Self-contained HTML replay: both pickers animated on the map, live KPIs."""
import json

TEMPLATE = r"""<!doctype html><meta charset=utf-8><title>Route replay</title>
<style>body{font:14px system-ui;margin:12px;background:#fafafa}canvas{border:1px solid #999;background:#fff;max-width:100%}
.k{display:inline-block;margin-right:28px;padding:6px 10px;border-radius:6px;background:#fff;border:1px solid #ccc}
b.l{color:#d1495b}b.o{color:#00798c}</style>
<h3 id=t></h3>
<div><span class=k><b class=l>List order</b> — time <span id=lt></span> · dist <span id=ld></span> · picked <span id=lp></span></span>
<span class=k><b class=o>Optimized</b> — time <span id=ot></span> · dist <span id=od></span> · picked <span id=op></span></span>
<span class=k>Time saved: <b id=sv></b></span></div>
<p><button id=pl>pause</button> speed <input id=sp type=range min=1 max=200 value=40> <span id=spv></span>x
<input id=sc type=range min=0 max=1000 value=0 style="width:300px"></p>
<canvas id=c></canvas>
<script>
const D=__DATA__;const cv=document.getElementById('c'),cx=cv.getContext('2d');
const S=Math.max(2,Math.min(8,Math.floor(1100/D.w)));cv.width=D.w*S;cv.height=D.h*S;
const bg=document.createElement('canvas');bg.width=cv.width;bg.height=cv.height;const bx=bg.getContext('2d');
D.grid.forEach((r,y)=>{for(let x=0;x<r.length;x++){if(r[x]=='#'){bx.fillStyle='#bbb';bx.fillRect(x*S,y*S,S,S)}}});
function pathLine(tl,col){bx.strokeStyle=col;bx.globalAlpha=.25;bx.lineWidth=1;bx.beginPath();
 tl.forEach((e,i)=>{const X=e[1]*S+S/2,Y=e[2]*S+S/2;i?bx.lineTo(X,Y):bx.moveTo(X,Y)});bx.stroke();bx.globalAlpha=1}
pathLine(D.list,'#d1495b');pathLine(D.opt,'#00798c');
D.stops.forEach(s=>{bx.fillStyle='#222';bx.fillRect(s[0]*S-1,s[1]*S-1,S+2,S+2)});
const T=Math.max(D.list[D.list.length-1][0],D.opt[D.opt.length-1][0]);
function st(tl,t){let lo=0,hi=tl.length-1;while(lo<hi){const m=(lo+hi+1)>>1;tl[m][0]<=t?lo=m:hi=m-1}return tl[lo]}
let t=0,run=true,last=null;
const f=(id,v)=>document.getElementById(id).textContent=v;
function draw(){cx.drawImage(bg,0,0);
 [[D.list,'#d1495b','l'],[D.opt,'#00798c','o']].forEach(([tl,col,k])=>{const e=st(tl,t),done=t>=tl[tl.length-1][0];
  cx.fillStyle=col;cx.beginPath();cx.arc(e[1]*S+S/2,e[2]*S+S/2,Math.max(4,S),0,7);cx.fill();
  f(k+'t',Math.min(t,tl[tl.length-1][0]).toFixed(0)+'s'+(done?' ✔':''));f(k+'d',e[3].toFixed(0)+'m');f(k+'p',e[4]+'/'+D.n)});
 const lt=D.list[D.list.length-1][0],ot=D.opt[D.opt.length-1][0];f('sv',(100*(1-ot/lt)).toFixed(1)+'% ('+lt.toFixed(0)+'s → '+ot.toFixed(0)+'s)');
 document.getElementById('sc').value=1000*t/T}
function tick(ts){if(last!==null&&run){t=Math.min(T,t+(ts-last)/1000*document.getElementById('sp').value)}
 last=ts;f('spv',document.getElementById('sp').value);draw();requestAnimationFrame(tick)}
document.getElementById('pl').onclick=e=>{run=!run;e.target.textContent=run?'pause':'play'};
document.getElementById('sc').oninput=e=>{t=T*e.target.value/1000};
document.getElementById('t').textContent=D.title;requestAnimationFrame(tick);
</script>"""


def write_html(path, store, base_tl, opt_tl, stops, title):
    def pack(tl):
        return [[round(e.t, 2), e.x, e.y, round(e.dist_m, 2), e.picked] for e in tl]
    data = {"title": title, "w": store.w, "h": store.h, "grid": store.rows, "n": len(stops),
            "stops": stops, "list": pack(base_tl), "opt": pack(opt_tl)}
    with open(path, "w") as f:
        f.write(TEMPLATE.replace("__DATA__", json.dumps(data, separators=(",", ":"))))
