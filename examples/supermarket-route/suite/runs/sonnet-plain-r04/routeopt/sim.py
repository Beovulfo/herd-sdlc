"""Step-by-step simulation of the picker walking a plan, with live KPIs."""
from __future__ import annotations
import bisect
from dataclasses import dataclass
from math import hypot


@dataclass(frozen=True)
class Params:
    speed_mps: float = 1.3     # walking speed while preparing the basket
    pick_s: float = 8.0        # default time to locate + pick + put in basket


@dataclass(frozen=True)
class Event:
    t: float          # seconds since entering the store (time-to-prepare so far)
    x: int
    y: int
    dist_m: float     # distance covered so far
    picked: int
    kind: str         # 'start' | 'move' | 'pick' | 'done'
    product: str = ""


def simulate(store, plan, params=Params()):
    """Generator: yields one Event per cell step / pick, in time order."""
    picks_at: dict[int, list] = {}
    for i, pid in zip(plan.pick_at, plan.order):
        picks_at.setdefault(i, []).append(pid)
    t = d = 0.0
    picked = 0
    x, y = plan.path[0]
    yield Event(0.0, x, y, 0.0, 0, "start")
    for k, (x, y) in enumerate(plan.path):
        if k:
            px, py = plan.path[k - 1]
            step = hypot(x - px, y - py) * store.cell_m
            d += step
            t += step / params.speed_mps
            yield Event(t, x, y, d, picked, "move")
        for pid in picks_at.get(k, ()):  # products sharing a pick cell
            prod = store.products[pid]
            t += prod.pick_s if prod.pick_s is not None else params.pick_s
            picked += 1
            yield Event(t, x, y, d, picked, "pick", pid)
    yield Event(t, x, y, d, picked, "done")


def timeline(store, plan, params=Params()):
    return list(simulate(store, plan, params))


def state_at(tl, t):
    """KPIs of a timeline at time t (position = last event not after t)."""
    i = bisect.bisect_right([e.t for e in tl], t) - 1
    return tl[max(i, 0)]


@dataclass
class Comparison:
    base_time: float
    opt_time: float
    base_dist: float
    opt_dist: float

    @property
    def time_saving(self):
        return 1 - self.opt_time / self.base_time if self.base_time else 0.0

    @property
    def dist_saving(self):
        return 1 - self.opt_dist / self.base_dist if self.base_dist else 0.0


def compare(base_tl, opt_tl):
    return Comparison(base_tl[-1].t, opt_tl[-1].t, base_tl[-1].dist_m, opt_tl[-1].dist_m)
