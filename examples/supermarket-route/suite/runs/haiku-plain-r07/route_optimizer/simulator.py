"""Step-by-step simulation of the delivery guy preparing a basket.

The simulator walks the grid cell by cell along the real shortest path between
consecutive stops. Each cell step advances the clock by ``step_length / speed``
and the odometer by ``step_length``. At each product the guy spends
``pick_time_s`` picking. When the last item is in the basket and the guy
reaches the packing point, the basket is ready.

KPIs (live, updated at every snapshot):
  * time-to-prepare-basket  seconds from entrance until the basket is ready
  * distance-covered        metres walked (odometer)
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Iterator

from .routing import shortest_path
from .store import Cell, StoreMap

SQRT2 = 2.0**0.5


@dataclass(frozen=True)
class Stop:
    """A point the delivery guy must visit. ``product_id`` None = packing point."""

    cell: Cell
    product_id: str | None = None
    label: str = ""


@dataclass(frozen=True)
class SimParams:
    walk_speed_mps: float = 1.2  # typical store walking speed
    pick_time_s: float = 8.0  # time to pick one item from the shelf
    packing_time_s: float = 0.0  # time to hand over / bag the basket


@dataclass(frozen=True)
class Snapshot:
    """State of the simulation after one step (a cell move or an event)."""

    t_s: float
    cell: Cell
    xy_m: tuple[float, float]
    distance_m: float
    picked: int
    total_items: int
    event: str  # "start" | "walk" | "pick" | "basket_ready"
    product_id: str | None = None

    @property
    def is_event(self) -> bool:
        return self.event != "walk"


@dataclass
class RunResult:
    label: str
    sequence: list[str]  # product ids in visiting order
    time_to_prepare_s: float = 0.0
    distance_m: float = 0.0
    walk_time_s: float = 0.0
    pick_time_s: float = 0.0
    events: list[Snapshot] = field(default_factory=list)
    path: list[Cell] = field(default_factory=list)


def iter_simulation(store: StoreMap, stops: list[Stop], params: SimParams) -> Iterator[Snapshot]:
    """Yield one snapshot per walked cell and per event, in time order."""
    if not stops or stops[-1].product_id is not None:
        raise ValueError("the last stop must be the packing point")
    total = sum(1 for s in stops if s.product_id is not None)
    t = 0.0
    dist = 0.0
    picked = 0
    cur = stops[0].cell
    yield Snapshot(0.0, cur, store.xy_m(cur), 0.0, 0, total, "start")

    for stop in stops[1:]:
        leg = shortest_path(store, cur, stop.cell)
        if leg is None:
            raise ValueError(f"stop {stop.label or stop.cell} is unreachable")
        _, cells = leg
        for a, b in zip(cells, cells[1:]):
            step_m = store.cell_size_m * (SQRT2 if a[0] != b[0] and a[1] != b[1] else 1.0)
            t += step_m / params.walk_speed_mps
            dist += step_m
            yield Snapshot(t, b, store.xy_m(b), dist, picked, total, "walk")
        cur = stop.cell

        if stop.product_id is not None:
            t += params.pick_time_s
            picked += 1
            yield Snapshot(t, cur, store.xy_m(cur), dist, picked, total, "pick", stop.product_id)
        else:
            t += params.packing_time_s
            yield Snapshot(t, cur, store.xy_m(cur), dist, picked, total, "basket_ready")


def run_simulation(
    store: StoreMap,
    stops: list[Stop],
    params: SimParams,
    label: str,
    on_snapshot: Callable[[Snapshot], None] | None = None,
    speed: float | None = None,
) -> RunResult:
    """Run the simulation, optionally pacing it in (scaled) real time.

    ``speed`` = simulated seconds per wall-clock second (e.g. 60 = one simulated
    minute per real second). ``None`` runs as fast as possible.
    """
    result = RunResult(
        label=label,
        sequence=[s.product_id for s in stops if s.product_id is not None],
    )
    prev_t = 0.0
    for snap in iter_simulation(store, stops, params):
        if speed:
            time.sleep(max(0.0, snap.t_s - prev_t) / speed)
        prev_t = snap.t_s
        if on_snapshot is not None:
            on_snapshot(snap)
        result.path.append(snap.cell)
        if snap.is_event:
            result.events.append(snap)
        if snap.event == "basket_ready":
            result.time_to_prepare_s = snap.t_s
            result.distance_m = snap.distance_m
    result.pick_time_s = sum(1 for e in result.events if e.event == "pick") * params.pick_time_s
    result.pick_time_s += params.packing_time_s
    result.walk_time_s = result.time_to_prepare_s - result.pick_time_s
    return result
