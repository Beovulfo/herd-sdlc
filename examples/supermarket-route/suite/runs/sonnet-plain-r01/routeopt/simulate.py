"""Step-by-step simulation of a picker following a Route, with live KPIs."""
from __future__ import annotations

import bisect
import json
from dataclasses import dataclass


@dataclass
class SimConfig:
    walk_speed_mps: float = 1.0   # picker pushing a cart
    pick_time_s: float = 8.0      # time to locate + grab + scan one item


class Timeline:
    def __init__(self, store, route, cfg):
        self.store, self.route, self.cfg = store, route, cfg
        step_s = store.cell_size_m / cfg.walk_speed_mps
        pick_at = {}
        for k, pid in route.picks:
            pick_at.setdefault(k, []).append(pid)
        t = d = 0.0
        self.t_arr, self.t_dep, self.dist = [], [], []
        self.pick_done = []  # (time item is in the basket, pid, path index)
        for k in range(len(route.path)):
            if k:
                t += step_s
                d += store.cell_size_m
            self.t_arr.append(t)
            self.dist.append(d)
            for pid in pick_at.get(k, ()):
                t += cfg.pick_time_s
                self.pick_done.append((t, pid, k))
            self.t_dep.append(t)
        self.total_time, self.total_distance = t, d
        self.basket_complete_time = self.pick_done[-1][0] if self.pick_done else 0.0
        self._done_times = [p[0] for p in self.pick_done]

    def state_at(self, T):
        k = max(0, bisect.bisect_right(self.t_arr, T) - 1)
        picked = bisect.bisect_right(self._done_times, T)
        return {"t": min(T, self.total_time), "step": k, "xy": self.store.xy(self.route.path[k]),
                "distance": self.dist[k], "picked": picked, "done": T >= self.total_time}


def compare(store, baseline, optimized, cfg):
    a, b = Timeline(store, baseline, cfg), Timeline(store, optimized, cfg)
    saving = lambda x, y: 100.0 * (x - y) / x if x else 0.0
    return a, b, {
        "items": len(baseline.picks),
        "baseline_time_s": a.total_time, "optimized_time_s": b.total_time,
        "baseline_distance_m": a.total_distance, "optimized_distance_m": b.total_distance,
        "time_saving_pct": saving(a.total_time, b.total_time),
        "distance_saving_pct": saving(a.total_distance, b.total_distance),
    }


def fmt_t(s):
    s = int(round(s))
    return f"{s // 60:d}:{s % 60:02d}"


def steps_rows(tl, label):
    for k, c in enumerate(tl.route.path):
        x, y = tl.store.xy(c)
        yield (label, k, x, y, round(tl.t_arr[k], 2), round(tl.dist[k], 2),
               bisect.bisect_right(tl._done_times, tl.t_arr[k]))


# ------------------------------------------------------------ HTML replay ---
def _route_json(tl):
    st = tl.store
    xy = [st.xy(c) for c in tl.route.path]
    done = {pid: t for t, pid, _ in tl.pick_done}
    return {
        "xs": [p[0] for p in xy], "ys": [p[1] for p in xy],
        "tArr": [round(t, 2) for t in tl.t_arr], "tDep": [round(t, 2) for t in tl.t_dep],
        "dist": [round(d, 2) for d in tl.dist],
        "picks": [[st.products[p].x, st.products[p].y, p, st.products[p].name, round(done[p], 2)]
                  for _, p in tl.route.picks],
        "total": round(tl.total_time, 2), "totalDist": round(tl.total_distance, 2),
    }


def write_html(path, store, base_tl, opt_tl, summary):
    data = {"name": store.name, "grid": store.grid, "cell": store.cell_size_m, "summary": summary, "stepS": store.cell_size_m / base_tl.cfg.walk_speed_mps,
            "routes": [dict(_route_json(base_tl), label="List order (not optimized)", color="#d1495b"),
                       dict(_route_json(opt_tl), label="Optimized route", color="#1b7f79")]}
    with open(path, "w") as f:
        f.write(_HTML.replace("__DATA__", json.dumps(data, separators=(",", ":"))))


_HTML = r"""<!doctype html><meta charset=utf-8><title>Route replay</title>
<style>
body{font:14px system-ui,sans-serif;margin:16px;background:#fafaf8;color:#222}
.bar{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:12px}
#sl{flex:1;min-width:240px}.row{display:flex;gap:20px;flex-wrap:wrap}
.panel h3{margin:0 0 6px}.kpi{display:flex;gap:18px;margin:6px 0;font-variant-numeric:tabular-nums}
.kpi b{display:block;font-size:20px}.kpi span{color:#666;font-size:12px}
#sum{padding:8px 12px;background:#e8f3f2;border-radius:6px;margin-bottom:12px}
button,select{font:inherit;padding:4px 10px}canvas{border:1px solid #ccc;background:#fff}
</style>
<h2 id=title></h2><div id=sum></div>
<div class=bar><button id=play>Play</button><button id=step>Step +1 move</button>
<button id=rst>Reset</button>
<label>Speed <select id=spd><option>1<option>5<option selected>20<option>60<option>200</select>x</label>
<input id=sl type=range min=0 value=0 step=0.5><b id=clk></b></div>
<div class=row id=panels></div>
<script>
const D=__DATA__, g=D.grid, H=g.length, W=g[0].length;
const cs=Math.max(3,Math.min(14,Math.floor((innerWidth-60)/(2*W))));
const fmt=s=>{s=Math.round(s);return Math.floor(s/60)+":"+String(s%60).padStart(2,"0")};
document.getElementById("title").textContent="Order-picking replay – "+D.name;
const S=D.summary;
document.getElementById("sum").textContent=`${S.items} items · time to prepare basket: ${fmt(S.baseline_time_s)} → ${fmt(S.optimized_time_s)} (${S.time_saving_pct.toFixed(1)}% faster) · distance: ${S.baseline_distance_m.toFixed(0)} m → ${S.optimized_distance_m.toFixed(0)} m (${S.distance_saving_pct.toFixed(1)}% shorter)`;
const base=document.createElement("canvas");base.width=W*cs;base.height=H*cs;
const bx=base.getContext("2d"),col={"#":"#4b4b4b",S:"#c9b78f",".":"#f6f3ec",E:"#5cb85c",K:"#8e5bd0"};
for(let y=0;y<H;y++)for(let x=0;x<W;x++){bx.fillStyle=col[g[y][x]]||"#f6f3ec";bx.fillRect(x*cs,y*cs,cs,cs)}
const maxT=Math.max(...D.routes.map(r=>r.total)), sl=document.getElementById("sl");sl.max=Math.ceil(maxT);
let T=0,playing=false,last=0;
const P=D.routes.map(r=>{
  const el=document.createElement("div");el.className="panel";
  el.innerHTML=`<h3 style="color:${r.color}">${r.label}</h3><div class=kpi>
  <div><b class=t>0:00</b><span>time to prepare basket</span></div>
  <div><b class=d>0 m</b><span>distance covered</span></div>
  <div><b class=n>0</b><span>items picked</span></div><div><b class=s></b><span>status</span></div></div>`;
  const c=document.createElement("canvas");c.width=W*cs;c.height=H*cs;el.appendChild(c);
  document.getElementById("panels").appendChild(el);
  return {r,el,ctx:c.getContext("2d")}});
function idx(a,T){let lo=0,hi=a.length-1;while(lo<hi){const m=(lo+hi+1)>>1;if(a[m]<=T)lo=m;else hi=m-1}return lo}
function draw(){
  document.getElementById("clk").textContent="t = "+fmt(T);sl.value=T;
  for(const p of P){const r=p.r,x=p.ctx,t=Math.min(T,r.total),k=idx(r.tArr,t);
    x.drawImage(base,0,0);
    x.lineWidth=Math.max(1,cs/4);x.lineJoin="round";
    x.strokeStyle=r.color+"33";x.beginPath();
    for(let i=0;i<r.xs.length;i++){const X=(r.xs[i]+.5)*cs,Y=(r.ys[i]+.5)*cs;i?x.lineTo(X,Y):x.moveTo(X,Y)}x.stroke();
    x.strokeStyle=r.color;x.lineWidth=Math.max(1.5,cs/3);x.beginPath();
    for(let i=0;i<=k;i++){const X=(r.xs[i]+.5)*cs,Y=(r.ys[i]+.5)*cs;i?x.lineTo(X,Y):x.moveTo(X,Y)}x.stroke();
    let n=0;for(const q of r.picks){const done=q[4]<=t;n+=done;
      x.beginPath();x.arc((q[0]+.5)*cs,(q[1]+.5)*cs,Math.max(2,cs*.6),0,7);
      x.fillStyle=done?"#2e9e44":"#f2b705";x.fill();x.strokeStyle="#333";x.lineWidth=1;x.stroke()}
    x.beginPath();x.arc((r.xs[k]+.5)*cs,(r.ys[k]+.5)*cs,Math.max(3,cs*.8),0,7);x.fillStyle=r.color;x.fill();
    x.strokeStyle="#000";x.stroke();
    const q=p.el;q.querySelector(".t").textContent=fmt(t);
    q.querySelector(".d").textContent=r.dist[k].toFixed(0)+" m";
    q.querySelector(".n").textContent=n+" / "+r.picks.length;
    q.querySelector(".s").textContent=T>=r.total?"DONE":(T<r.tDep[k]&&T>=r.tArr[k]&&r.tDep[k]>r.tArr[k]?"picking":"walking");}
}
function tick(ts){if(playing){T=Math.min(maxT,T+(ts-last)/1000*+spd.value);last=ts;
  if(T>=maxT){playing=false;play.textContent="Play"}draw();requestAnimationFrame(tick)}}
play.onclick=()=>{playing=!playing;play.textContent=playing?"Pause":"Play";last=performance.now();if(playing){if(T>=maxT)T=0;requestAnimationFrame(tick)}};
step.onclick=()=>{playing=false;play.textContent="Play";T=Math.min(maxT,T+D.stepS);draw()};
rst.onclick=()=>{playing=false;play.textContent="Play";T=0;draw()};
sl.oninput=()=>{T=+sl.value;draw()};
draw();
</script>"""
