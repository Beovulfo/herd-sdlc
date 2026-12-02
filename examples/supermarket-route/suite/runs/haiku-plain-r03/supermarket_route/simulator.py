"""Step-by-step simulation of the picker walking a route, with running KPIs.

Time model: walking one cell takes cell_size_m / walk_speed_mps seconds; each pick
takes pick_time_s seconds (the picker stops, scans and places the item).
KPIs:
  time_to_prepare_s  simulated time from entrance to arrival at checkout (basket ready)
  distance_m         metres walked
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional

from .pathing import WalkDistances
from .planner import RoutePlan
from .store import Store


@dataclass(frozen=True)
class Snapshot:
    t_s: float
    distance_m: float
    picked: int
    total_picks: int
    cell: int
    event: str          # "step" | "pick" | "done"
    next_stop: str      # label of the stop the picker is heading to / just picked


@dataclass
class RouteResult:
    name: str
    time_to_prepare_s: float
    distance_m: float
    walk_time_s: float
    pick_time_s: float
    picks: list         # (t_s, distance_m, label) at each pick
    trail: list         # every cell visited, in order


def run_route(store: Store, dist: WalkDistances, plan: RoutePlan,
              walk_speed_mps: float = 1.2, pick_time_s: float = 4.0,
              pace: float = 0.0,
              on_step: Optional[Callable[[Snapshot], None]] = None) -> RouteResult:
    """Simulate the route cell by cell. `pace` = simulated seconds per real second
    (0 = run as fast as possible); `on_step` receives a Snapshot per step/pick/done."""
    if walk_speed_mps <= 0:
        raise ValueError("walk speed must be positive")
    step_m = store.cell_size_m
    step_t = step_m / walk_speed_mps
    total = sum(1 for s in plan.stops if s.kind == "pick")

    t = 0.0
    walk_t = 0.0
    dist_m = 0.0
    picked = 0
    picks = []
    trail = [plan.stops[0].cell]

    def emit(snap: Snapshot, dt: float) -> None:
        if pace > 0 and dt > 0:
            time.sleep(dt / pace)
        if on_step is not None:
            on_step(snap)

    for stop in plan.stops[1:]:
        for cell in dist.path(trail[-1], stop.cell)[1:]:
            t += step_t
            walk_t += step_t
            dist_m += step_m
            trail.append(cell)
            emit(Snapshot(t, dist_m, picked, total, cell, "step", stop.label), step_t)
        if stop.kind == "pick":
            t += pick_time_s
            picked += 1
            picks.append((t, dist_m, stop.label))
            emit(Snapshot(t, dist_m, picked, total, stop.cell, "pick", stop.label), pick_time_s)
        elif stop.kind == "checkout":
            emit(Snapshot(t, dist_m, picked, total, stop.cell, "done", stop.label), 0.0)

    return RouteResult(
        name=plan.name,
        time_to_prepare_s=t,
        distance_m=dist_m,
        walk_time_s=walk_t,
        pick_time_s=picked * pick_time_s,
        picks=picks,
        trail=trail,
    )
