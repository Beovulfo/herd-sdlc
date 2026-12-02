"""Step-by-step simulation of the delivery guy preparing a basket.

The walker starts at the entrance, visits each pick point in the planned
order (spending `pick_time_s` at each product), then walks to the checkout.
Every cell step and every pick is emitted as an Event, so a UI or a terminal
can replay the route in real time and read the KPIs as they evolve:

* time_to_prepare_s : elapsed time when the basket reaches the checkout
* distance_m       : metres walked so far
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Callable, Iterator, Optional, Sequence

from .pathing import PathFinder, SQRT2
from .store import Product, Store

WALK_SPEED_MPS = 1.2
PICK_TIME_S = 4.0


@dataclass(frozen=True)
class Event:
    kind: str                       # "move" | "pick" | "ready"
    t: float                        # seconds since start
    dt: float                       # seconds since previous event
    distance_m: float               # cumulative metres walked
    cell: tuple[int, int]
    product: Optional[Product] = None


@dataclass(frozen=True)
class KPIs:
    time_to_prepare_s: float
    distance_m: float
    items_picked: int


class Simulator:
    def __init__(
        self,
        store: Store,
        pathfinder: PathFinder,
        walk_speed_mps: float = WALK_SPEED_MPS,
        pick_time_s: float = PICK_TIME_S,
    ) -> None:
        if walk_speed_mps <= 0 or pick_time_s < 0:
            raise ValueError("walk speed must be > 0 and pick time >= 0")
        self.store = store
        self.pf = pathfinder
        self.walk = walk_speed_mps
        self.pick = pick_time_s

    def events(self, stops: Sequence[Product]) -> Iterator[Event]:
        cs = self.store.cell_size_m
        cur = self.store.entrance
        t = 0.0
        dist = 0.0
        legs: list[tuple[tuple[int, int], Optional[Product]]] = [
            (self.store.pick_point(p), p) for p in stops
        ]
        legs.append((self.store.checkout, None))
        for target, product in legs:
            path = self.pf.cell_path(cur, target)
            for a, b in zip(path, path[1:]):
                diagonal = a[0] != b[0] and a[1] != b[1]
                step = cs * (SQRT2 if diagonal else 1.0)
                dt = step / self.walk
                t += dt
                dist += step
                yield Event("move", t, dt, dist, b)
            cur = target
            if product is not None:
                t += self.pick
                yield Event("pick", t, self.pick, dist, target, product)
        yield Event("ready", t, 0.0, dist, self.store.checkout)

    def run(
        self,
        stops: Sequence[Product],
        on_event: Optional[Callable[[Event], None]] = None,
        realtime: bool = False,
        speed: float = 1.0,
    ) -> KPIs:
        """Replay the route. With realtime=True, sleeps dt/speed between events."""
        last: Optional[Event] = None
        picked = 0
        for ev in self.events(stops):
            if realtime and ev.dt > 0:
                time.sleep(ev.dt / speed)
            if on_event is not None:
                on_event(ev)
            if ev.kind == "pick":
                picked += 1
            last = ev
        if last is None:
            return KPIs(0.0, 0.0, 0)
        return KPIs(time_to_prepare_s=last.t, distance_m=last.distance_m, items_picked=picked)


def analytic_kpis(sim: Simulator, distance_m: float, n_items: int) -> tuple[float, float]:
    """Closed-form time for a route of given length: walk + picks."""
    return distance_m / sim.walk + n_items * sim.pick, distance_m
