"""Step-by-step simulation of the picker walking a Plan, with live KPIs.

KPIs
  time-to-prepare-basket : seconds from entering the store until every item is picked
                           and the basket is at the checkout/packing point
  distance-covered       : metres walked so far
Time model: walking at `walk_speed` m/s (one grid step = cell_size/speed seconds) plus
`pick_time` seconds of dwell per item.
"""
from __future__ import annotations
import time
from dataclasses import dataclass, field


@dataclass
class Frame:
    t: float          # seconds elapsed
    dist: float       # metres walked
    cell: int
    picked: int
    event: str = ""   # non-empty when something happens (pick / arrival)


@dataclass
class Trace:
    name: str
    frames: list
    path: list        # every cell visited, in order
    picks: dict       # index in `path` -> Product
    n_items: int
    walk_time: float
    pick_total: float

    @property
    def total_time(self):
        return self.frames[-1].t

    @property
    def total_dist(self):
        return self.frames[-1].dist


def simulate(store, plan, walk_speed=1.2, pick_time=8.0):
    step_t = store.cell_m / walk_speed
    path, picks = [plan.start], {}
    cur = plan.start
    for prod, cell in plan.stops:
        seg = store.path(cur, cell)
        path.extend(seg[1:])
        picks[len(path) - 1] = prod
        cur = cell
    path.extend(store.path(cur, plan.end)[1:])
    frames = [Frame(0.0, 0.0, path[0], 0, "enter store")]
    t = d = 0.0
    n = 0
    for k, cell in enumerate(path):
        if k > 0:
            t += step_t
            d += store.cell_m
            frames.append(Frame(t, d, cell, n))
        if k in picks:
            n += 1
            t += pick_time
            frames.append(Frame(t, d, cell, n, f"picked {picks[k].id}:{picks[k].name}"))
    frames[-1].event = (frames[-1].event + "; " if frames[-1].event else "") + "basket ready at checkout"
    return Trace(plan.name, frames, path, picks, len(plan.stops), t - n * pick_time, n * pick_time)


def _state(trace, t, ptr):
    fr = trace.frames
    while ptr + 1 < len(fr) and fr[ptr + 1].t <= t:
        ptr += 1
    return ptr


def compare(store, opt, base, tick=60.0, live=False, speedup=60.0, out=print):
    """Replay both traces in lockstep, printing KPIs at every pick and every `tick` seconds
    of simulated time. With live=True the replay is paced in real time / speedup."""
    ends = max(opt.total_time, base.total_time)
    ev = sorted([(f.t, 0, f) for f in opt.frames if f.event and f.t > 0] +
                [(f.t, 1, f) for f in base.frames if f.event and f.t > 0], key=lambda e: e[:2])
    ticks = [i * tick for i in range(1, int(ends // tick) + 1)]
    timeline = sorted([(t, 2, None) for t in ticks] + ev, key=lambda e: e[:2])
    pa = pb = 0
    last = 0.0
    hdr = f"{'sim time':>9} | {opt.name:^30} | {base.name:^30} | event"
    out(hdr)
    out("-" * len(hdr))
    for t, who, fr in timeline:
        if live and t > last:
            time.sleep((t - last) / speedup)
        last = t
        pa, pb = _state(opt, t, pa), _state(base, t, pb)
        a, b = opt.frames[pa], base.frames[pb]
        txt = ""
        if fr is not None:
            txt = f"[{'OPT ' if who == 0 else 'LIST'}] {fr.event}"
        out(f"{_fmt(t):>9} | {_kpi(a, opt):^30} | {_kpi(b, base):^30} | {txt}")
    return summary(opt, base)


def _fmt(s):
    s = int(round(s))
    return f"{s // 60:02d}:{s % 60:02d}"


def _kpi(f, tr):
    return f"{f.dist:7.1f} m  {f.picked:3d}/{tr.n_items:<3d} items"


def summary(opt, base):
    ts = 1 - opt.total_time / base.total_time if base.total_time else 0.0
    ds = 1 - opt.total_dist / base.total_dist if base.total_dist else 0.0
    return {
        "optimized": {"time_s": opt.total_time, "distance_m": opt.total_dist},
        "list_order": {"time_s": base.total_time, "distance_m": base.total_dist},
        "time_saving_pct": 100 * ts, "distance_saving_pct": 100 * ds,
        "meets_30pct_target": ts > 0.30,
    }
