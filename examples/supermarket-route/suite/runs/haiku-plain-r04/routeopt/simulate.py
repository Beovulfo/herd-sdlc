"""Step-by-step simulation of the delivery picker.

The picker walks the route one grid cell at a time. Each step adds
step_length / walk_speed seconds. Each product pick adds pick_time_s seconds.
After every event the KPIs are updated:

  time_to_prepare_s : elapsed time since the picker left the entrance
  distance_m        : walking distance covered so far
  picked / remaining: items collected so far / still to collect

The basket is ready when the picker arrives at the checkout after the last pick.
"""

from __future__ import annotations

import math
import time
from dataclasses import asdict, dataclass, field
from typing import Callable

from .planner import Route
from .store import Cell, Store


@dataclass
class Event:
    t_s: float
    kind: str                 # 'start' | 'move' | 'pick' | 'ready'
    cell: Cell
    distance_m: float
    picked: int
    remaining: int
    product_id: str | None = None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["cell"] = list(self.cell)
        return d


@dataclass
class SimResult:
    label: str
    time_to_prepare_s: float
    distance_m: float
    walk_time_s: float
    pick_time_s: float
    events: list[Event] = field(default_factory=list)
    pick_log: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "time_to_prepare_s": self.time_to_prepare_s,
            "distance_m": self.distance_m,
            "walk_time_s": self.walk_time_s,
            "pick_time_s": self.pick_time_s,
            "pick_log": self.pick_log,
            "events": [e.to_dict() for e in self.events],
        }


class BasketSimulator:
    def __init__(self, store: Store, walk_speed_mps: float = 1.2, pick_time_s: float = 6.0) -> None:
        if walk_speed_mps <= 0:
            raise ValueError("walk_speed_mps must be positive")
        if pick_time_s < 0:
            raise ValueError("pick_time_s must be >= 0")
        self.store = store
        self.walk_speed = float(walk_speed_mps)
        self.pick_time = float(pick_time_s)

    def run(
        self,
        route: Route,
        on_event: Callable[[Event], None] | None = None,
        realtime: float = 0.0,
    ) -> SimResult:
        """Simulate the route. realtime > 0 sleeps to run at that multiple of real time
        (e.g. 60 = one simulated minute per real second); 0 runs as fast as possible."""
        n = len(route.picks)
        t = 0.0
        dist = 0.0
        walk_t = 0.0
        pick_t = 0.0
        picked = 0
        result = SimResult(route.label, 0.0, 0.0, 0.0, 0.0)

        def emit(ev: Event) -> None:
            result.events.append(ev)
            if on_event is not None:
                on_event(ev)

        def pace(seconds: float) -> None:
            if realtime > 0 and seconds > 0:
                time.sleep(seconds / realtime)

        start = route.legs[0][0]
        emit(Event(0.0, "start", start, 0.0, 0, n))

        for k, path in enumerate(route.legs):
            for a, b in zip(path, path[1:]):
                diagonal = a[0] != b[0] and a[1] != b[1]
                step_m = self.store.cell_size_m * (math.sqrt(2.0) if diagonal else 1.0)
                dt = step_m / self.walk_speed
                t += dt
                walk_t += dt
                dist += step_m
                emit(Event(t, "move", b, dist, picked, n - picked))
                pace(dt)

            if k < n:  # arrived at the access cell of pick k
                prod = route.picks[k]
                t += self.pick_time
                pick_t += self.pick_time
                picked += 1
                emit(Event(t, "pick", path[-1], dist, picked, n - picked, prod.id))
                result.pick_log.append({
                    "product_id": prod.id,
                    "name": prod.name,
                    "t_s": round(t, 3),
                    "distance_m": round(dist, 3),
                })
                pace(self.pick_time)
            else:  # arrived at checkout: basket ready
                emit(Event(t, "ready", path[-1], dist, picked, n - picked))

        result.time_to_prepare_s = t
        result.distance_m = dist
        result.walk_time_s = walk_t
        result.pick_time_s = pick_t
        return result


def saving_pct(baseline: float, optimized: float) -> float:
    if baseline <= 0:
        return 0.0
    return 100.0 * (baseline - optimized) / baseline
