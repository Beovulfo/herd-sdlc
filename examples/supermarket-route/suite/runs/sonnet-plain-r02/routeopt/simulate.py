"""Step-by-step simulation of a picker following a route, with live KPIs."""
from __future__ import annotations

import bisect
import sys
import time
from dataclasses import dataclass


@dataclass
class Config:
    walk_speed_mps: float = 1.2   # picker pushing a cart
    pick_time_s: float = 8.0      # locate + grab + put in basket, per item
    cell_size_m: float = 1.0


class Timeline:
    """Discrete events of one route. Event i happens at time t[i] (when it completes)."""

    def __init__(self, route, grid, store, cfg):
        step_t = cfg.cell_size_m / cfg.walk_speed_mps
        self.t, self.dist, self.cell, self.picked, self.kind, self.pid = [0.0], [0.0], [route.cells[0]], [0], ["start"], [None]
        t = d = 0.0
        n = 0
        self.pick_s = self.walk_s = 0.0
        for i, c in enumerate(route.cells):
            if i:
                t += step_t
                d += cfg.cell_size_m
                self.walk_s += step_t
                self._add(t, d, c, n, "move", None)
            for pid in route.pick_at.get(i, ()):
                t += cfg.pick_time_s
                n += 1
                self.pick_s += cfg.pick_time_s
                self._add(t, d, c, n, "pick", pid)
        self.total = len(route.order)
        self.grid, self.store = grid, store

    def _add(self, t, d, c, n, k, pid):
        self.t.append(t); self.dist.append(d); self.cell.append(c)
        self.picked.append(n); self.kind.append(k); self.pid.append(pid)

    @property
    def finish_time(self):
        return self.t[-1]

    @property
    def distance(self):
        return self.dist[-1]

    def index_at(self, t):
        return bisect.bisect_right(self.t, t) - 1

    def state_at(self, t):
        i = self.index_at(t)
        return dict(i=i, t=min(t, self.t[-1]), dist=self.dist[i], cell=self.cell[i],
                    picked=self.picked[i], done=i == len(self.t) - 1)


def fmt_t(s):
    s = int(round(s))
    return f"{s // 3600:d}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def kpi_line(label, st, total):
    flag = "READY" if st["done"] else "     "
    return (f"{label:<10} time {fmt_t(st['t']):>8}  distance {st['dist']:8.1f} m  "
            f"picked {st['picked']:>3}/{total}  {flag}")


def summary(opt, base, total_items):
    """Final KPI comparison."""
    lines = []
    ts = 1 - opt.finish_time / base.finish_time if base.finish_time else 0.0
    ds = 1 - opt.distance / base.distance if base.distance else 0.0
    lines.append(f"{'':<14}{'list order':>14}{'optimized':>14}{'saving':>10}")
    lines.append(f"{'time-to-prepare':<14}{fmt_t(base.finish_time):>14}{fmt_t(opt.finish_time):>14}{ts:>9.1%}")
    lines.append(f"{'distance (m)':<14}{base.distance:>14.1f}{opt.distance:>14.1f}{ds:>9.1%}")
    lines.append(f"{'  walking':<14}{fmt_t(base.walk_s):>14}{fmt_t(opt.walk_s):>14}")
    lines.append(f"{'  picking':<14}{fmt_t(base.pick_s):>14}{fmt_t(opt.pick_s):>14}")
    return "\n".join(lines), ts, ds


def run_log(store, grid, opt_tl, base_tl, out=sys.stdout, every_s=None):
    """Event-driven textual simulation: one line per pick, both couriers on one clock."""
    total = opt_tl.total
    events = [(opt_tl.t[i], "optimized", i) for i, k in enumerate(opt_tl.kind) if k == "pick"]
    events += [(base_tl.t[i], "list", i) for i, k in enumerate(base_tl.kind) if k == "pick"]
    events.sort()
    out.write("clock   event                                  | optimized                    | list order\n")
    for t, who, i in events:
        tl = opt_tl if who == "optimized" else base_tl
        pid = tl.pid[i]
        o, b = opt_tl.state_at(t), base_tl.state_at(t)
        name = store.products[pid].name
        out.write(f"{fmt_t(t):>6}  {who:<9} picked {pid} {name[:16]:<16} | "
                  f"{o['dist']:7.1f} m {o['picked']:>3}/{total} {'READY' if o['done'] else '     '} | "
                  f"{b['dist']:7.1f} m {b['picked']:>3}/{total} {'READY' if b['done'] else ''}\n")


def write_csv(path, timelines):
    with open(path, "w") as f:
        f.write("route,step,time_s,x,y,distance_m,picked,event,product\n")
        for name, tl in timelines.items():
            for i in range(len(tl.t)):
                x, y = tl.grid.xy(tl.cell[i])
                f.write(f"{name},{i},{tl.t[i]:.2f},{x},{y},{tl.dist[i]:.1f},{tl.picked[i]},{tl.kind[i]},{tl.pid[i] or ''}\n")


# ------------------------------------------------------------ animation ------

class View:
    """Scrolling ASCII viewport that follows the picker."""

    def __init__(self, store, grid, tl, cols=70, rows=15, color=True):
        self.store, self.grid, self.tl = store, grid, tl
        self.cols, self.rows, self.color = cols, rows, color
        self.loc = {}
        for p in store.products.values():
            for xy in p.locations:
                self.loc.setdefault(tuple(xy), []).append(p.id)
        self.wanted = {pid for pid in tl.pid if pid}
        self.trail, self.done_ids, self.ptr = set(), set(), 0

    def render(self, st):
        tl, g = self.tl, self.grid
        while self.ptr <= st["i"]:
            self.trail.add(tl.cell[self.ptr])
            if tl.pid[self.ptr]:
                self.done_ids.add(tl.pid[self.ptr])
            self.ptr += 1
        px, py = g.xy(st["cell"])
        x0 = min(max(px - self.cols // 2, 0), max(g.w - self.cols, 0))
        y0 = min(max(py - self.rows // 2, 0), max(g.h - self.rows, 0))
        c = (lambda code, s: f"\x1b[{code}m{s}\x1b[0m") if self.color else (lambda code, s: s)
        out = []
        for y in range(y0, min(y0 + self.rows, g.h)):
            line = []
            for x in range(x0, min(x0 + self.cols, g.w)):
                ids = [i for i in self.loc.get((x, y), ()) if i in self.wanted]
                if (x, y) == (px, py):
                    ch = c("1;93", "@")
                elif ids:
                    ch = c("32", "+") if all(i in self.done_ids for i in ids) else c("1;91", "*")
                elif self.store.rows[y][x] != ".":
                    ch = c("90", "#")
                elif g.idx(x, y) in self.trail:
                    ch = c("36", "·")
                elif (x, y) == tuple(self.store.start):
                    ch = "S"
                elif (x, y) == tuple(self.store.end):
                    ch = "E"
                else:
                    ch = " "
                line.append(ch)
            out.append("".join(line))
        return out


def animate(store, grid, opt_tl, base_tl, speed=30.0, fps=12, view="both", cols=70, rows=14, color=None):
    color = sys.stdout.isatty() if color is None else color
    views = {}
    if view in ("both", "optimized"):
        views["optimized"] = (opt_tl, View(store, grid, opt_tl, cols, rows, color))
    if view in ("both", "list"):
        views["list order"] = (base_tl, View(store, grid, base_tl, cols, rows, color))
    horizon = max(opt_tl.finish_time, base_tl.finish_time)
    total = opt_tl.total
    t0 = time.time()
    sys.stdout.write("\x1b[2J")
    while True:
        t = (time.time() - t0) * speed
        t = min(t, horizon)
        buf = ["\x1b[H" + f"{store.name}  |  {total} items  |  legend: @ picker  * to pick  + picked  · trail  # shelf   (x{speed:g} speed)\x1b[K"]
        for name, (tl, v) in views.items():
            st = tl.state_at(t)
            buf.append(kpi_line(name, st, total) + "\x1b[K")
            buf.extend(l + "\x1b[K" for l in v.render(st))
        o, b = opt_tl.state_at(t), base_tl.state_at(t)
        buf.append(f"-- live KPIs @ {fmt_t(t)}: optimized {o['dist']:.0f} m / list order {b['dist']:.0f} m walked --\x1b[K")
        sys.stdout.write("\n".join(buf) + "\n")
        sys.stdout.flush()
        if t >= horizon:
            break
        time.sleep(1.0 / fps)
