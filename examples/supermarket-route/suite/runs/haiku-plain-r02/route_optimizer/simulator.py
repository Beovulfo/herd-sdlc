"""Step-by-step simulation of the delivery guy walking the store.

The simulator walks one grid cell at a time, so the KPIs it reports are the
ground truth for a given visiting order:

* ``time_to_prepare_s``: seconds from leaving the entrance until the basket is
  at the checkout (walking time + picking time for every item);
* ``distance_m``: metres walked.

Time model (configurable): walking speed (m/s) gives the time per cell
(``cell_size_m / walk_speed``); every pick costs ``pick_time_s``.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

from .planner import Planner
from .store import Product, Store


@dataclass
class Event:
    kind: str  # "step" | "pick" | "done"
    time_s: float
    distance_m: float
    picked: int
    cell: tuple[int, int]
    label: str = ""


@dataclass
class RunResult:
    name: str
    sequence: list[str]  # product ids in visiting order
    time_to_prepare_s: float
    distance_m: float
    steps: int
    picks: list[tuple[str, float]] = field(default_factory=list)  # (product id, time picked)
    trace: list[int] = field(default_factory=list)  # flat cells visited, starting at the entrance


def _path_to(store: Store, source: int, targets: set[int]) -> list[int]:
    """Shortest walk from ``source`` to any target cell. Returns cells after ``source``."""
    if source in targets:
        return []
    prev = {source: -1}
    queue = deque([source])
    while queue:
        i = queue.popleft()
        for j in store.neighbours(i):
            if j in prev:
                continue
            prev[j] = i
            if j in targets:
                path = []
                c = j
                while c != source:
                    path.append(c)
                    c = prev[c]
                path.reverse()
                return path
            queue.append(j)
    raise RuntimeError("target unreachable from current position")


def simulate(
    store: Store,
    items: list[Product],
    pick_cells: list[int],
    name: str = "route",
    walk_speed_mps: float = 1.2,
    pick_time_s: float = 6.0,
    on_event: Callable[[Event], None] | None = None,
    speed_factor: float = 0.0,
) -> RunResult:
    """Walk the visiting order cell by cell, then deliver the basket to the checkout.

    ``pick_cells[k]`` is the cell the delivery guy picks ``items[k]`` from (as
    chosen by ``Planner.assign``).
    ``speed_factor`` > 0 sleeps between steps so the run plays back in real time
    (``speed_factor=1``) or accelerated (``speed_factor=20``). 0 runs instantly.
    """
    if len(pick_cells) != len(items):
        raise ValueError("need exactly one pick cell per item")
    if walk_speed_mps <= 0 or pick_time_s < 0:
        raise ValueError("walk speed must be positive and pick time non-negative")
    step_s = store.cell_size_m / walk_speed_mps
    pos = store.entrance
    steps = 0
    picked = 0
    picks: list[tuple[str, float]] = []
    trace = [pos]

    def now() -> float:
        return steps * step_s + picked * pick_time_s

    def emit(kind: str, label: str = "") -> None:
        if on_event is not None:
            on_event(Event(kind, now(), steps * store.cell_size_m, picked, store.xy(pos), label))

    legs = [(p.id, {c}, p.short_name) for p, c in zip(items, pick_cells)]
    legs.append(("checkout", {store.checkout}, "checkout"))

    for product_id, targets, short_name in legs:
        for cell in _path_to(store, pos, targets):
            pos = cell
            steps += 1
            trace.append(cell)
            emit("step")
            if speed_factor > 0:
                time.sleep(step_s / speed_factor)
        if product_id != "checkout":
            picked += 1
            picks.append((product_id, now()))
            emit("pick", short_name)

    emit("done", "checkout")
    return RunResult(
        name=name,
        sequence=[p.id for p in items],
        time_to_prepare_s=now(),
        distance_m=steps * store.cell_size_m,
        steps=steps,
        picks=picks,
        trace=trace,
    )


def compare(
    store: Store,
    items: list[Product],
    walk_speed_mps: float = 1.2,
    pick_time_s: float = 6.0,
    on_event: Callable[[str, Event], None] | None = None,
    speed_factor: float = 0.0,
    planner: Planner | None = None,
) -> dict:
    """Simulate the list-order route and the optimized route on the same basket.

    The optimized route is never longer than the list order: if the solver's
    order turns out worse after pick-cell assignment, the list order is used.
    """
    planner = planner or Planner(store, items)
    identity = list(range(len(items)))
    base_cells, base_cost = planner.assign(identity)
    order = planner.optimal_order()
    opt_cells, opt_cost = planner.assign(order)
    if opt_cost > base_cost:
        order, opt_cells = identity, base_cells

    def hook(label):
        if on_event is None:
            return None
        return lambda ev: on_event(label, ev)

    baseline = simulate(store, items, base_cells, "list-order", walk_speed_mps, pick_time_s,
                        hook("list-order"), speed_factor)
    optimized = simulate(store, [items[k] for k in order], opt_cells, "optimized", walk_speed_mps,
                         pick_time_s, hook("optimized"), speed_factor)

    def saving(base: float, new: float) -> float:
        return (base - new) / base * 100.0 if base > 0 else 0.0

    return {
        "baseline": baseline,
        "optimized": optimized,
        "time_saving_pct": saving(baseline.time_to_prepare_s, optimized.time_to_prepare_s),
        "distance_saving_pct": saving(baseline.distance_m, optimized.distance_m),
        "time_saved_s": baseline.time_to_prepare_s - optimized.time_to_prepare_s,
        "distance_saved_m": baseline.distance_m - optimized.distance_m,
    }
