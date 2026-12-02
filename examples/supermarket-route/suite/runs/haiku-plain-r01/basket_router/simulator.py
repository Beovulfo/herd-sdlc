"""Step-by-step simulation of the delivery guy preparing a basket.

The walker moves cell by cell along each route leg. Every step advances the
simulated clock by ``step_length / walk_speed`` and the distance counter by
``step_length``. Every pick adds ``pick_time_s``. Each step and pick emits an event
with a snapshot of the KPIs:

* time_to_prepare_basket_s: simulated seconds from the entrance until the basket is
  ready at the checkout (walking + picking).
* distance_covered_m: metres walked so far.

With ``realtime_factor`` set (e.g. 60 = one simulated minute per real second) the
simulator sleeps so the run can be watched live.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from typing import Callable, Optional

from .planner import Route
from .store import Cell, Product, StoreMap


@dataclass
class Kpis:
    time_to_prepare_basket_s: float = 0.0
    distance_covered_m: float = 0.0
    items_picked: int = 0
    items_total: int = 0
    ready: bool = False


@dataclass(frozen=True)
class SimEvent:
    kind: str                      # 'start' | 'step' | 'pick' | 'ready'
    cell: Cell
    kpis: Kpis                     # snapshot at this event
    product: Optional[Product] = None


def simulate(
    store: StoreMap,
    route: Route,
    walk_speed_mps: float = 1.2,
    pick_time_s: float = 4.0,
    realtime_factor: Optional[float] = None,
    on_event: Optional[Callable[[SimEvent], None]] = None,
) -> Kpis:
    if walk_speed_mps <= 0:
        raise ValueError("walk_speed_mps must be positive")
    if pick_time_s < 0:
        raise ValueError("pick_time_s must be >= 0")

    emit = on_event or (lambda event: None)
    kpis = Kpis(items_total=len(route.stops))
    emit(SimEvent("start", route.paths[0][0], replace(kpis)))

    def wait(seconds: float) -> None:
        if realtime_factor:
            time.sleep(seconds / realtime_factor)

    for leg, path in enumerate(route.paths):
        for a, b in zip(path, path[1:]):
            step_m = store.step_length_m(a, b)
            dt = step_m / walk_speed_mps
            wait(dt)
            kpis.time_to_prepare_basket_s += dt
            kpis.distance_covered_m += step_m
            emit(SimEvent("step", b, replace(kpis)))

        if leg < len(route.stops):
            wait(pick_time_s)
            kpis.time_to_prepare_basket_s += pick_time_s
            kpis.items_picked += 1
            emit(SimEvent("pick", path[-1], replace(kpis), product=route.stops[leg]))

    kpis.ready = True
    emit(SimEvent("ready", route.paths[-1][-1], replace(kpis)))
    return kpis
