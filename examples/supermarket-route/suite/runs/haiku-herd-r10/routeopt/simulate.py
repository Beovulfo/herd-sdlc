"""Step-by-step walk of a route: one record per single-cell move or pick."""

from __future__ import annotations

from dataclasses import dataclass

from .planner import build_costs, optimize_order


@dataclass(frozen=True)
class Step:
    route: str
    number: int
    action: str            # 'move' or 'pick'
    cell: tuple            # (x, y) reached by this step
    item: str | None       # product id for picks
    distance: int          # cumulative cells walked
    time: float            # cumulative seconds: distance / speed + picks * pick_seconds


@dataclass(frozen=True)
class Route:
    name: str
    ids: list
    steps: list
    distance: int
    time: float


@dataclass(frozen=True)
class Comparison:
    optimized: Route
    listorder: Route

    @property
    def saving(self):
        """Percent of time saved by the optimized route against the list-order route."""
        if self.listorder.time <= 0:
            return 0.0
        return (self.listorder.time - self.optimized.time) / self.listorder.time * 100.0


def timing(distance, picks, speed, pick_seconds):
    return distance / speed + picks * pick_seconds


def walk(store, ids, speed, pick_seconds, name):
    """Walk the store visiting the products in order; return the Route with its step trace."""
    grid = store.grid
    steps = []
    cur = store.start
    distance = 0
    picks = 0

    def emit(action, cell, item):
        steps.append(Step(name, len(steps) + 1, action, grid.xy(cell), item,
                          distance, timing(distance, picks, speed, pick_seconds)))

    def move_to(target):
        nonlocal cur, distance
        if target == cur:
            return
        dist, parent = grid.search(cur, {target})
        if dist[target] < 0:
            raise ValueError("no walkable path between two stops")
        for cell in grid.path(parent, cur, target):
            distance += 1
            emit("move", cell, None)
        cur = target

    for pid in ids:
        move_to(store.pick[pid])
        picks += 1
        emit("pick", cur, pid)
    if store.end is not None:
        move_to(store.end)
    return Route(name, list(ids), steps, distance, timing(distance, picks, speed, pick_seconds))


def compare(store, ids, speed=1.0, pick_seconds=5.0):
    """Optimize the visiting order, then walk both the optimized and the list-order routes."""
    costs = build_costs(store, ids)
    order = optimize_order(costs)
    optimized = walk(store, [ids[i] for i in order], speed, pick_seconds, "optimized")
    listorder = walk(store, ids, speed, pick_seconds, "list-order")
    return Comparison(optimized, listorder)


def fmt(value):
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text or "0"


def format_step(step):
    x, y = step.cell
    if step.action == "move":
        detail = f"move cell={x},{y}"
    else:
        detail = f"pick item={step.item} cell={x},{y}"
    return f"{step.route} step={step.number} {detail} distance={step.distance} time={fmt(step.time)}"


def summary_lines(comparison):
    o, l = comparison.optimized, comparison.listorder
    return [
        f"optimized: distance={o.distance} time={fmt(o.time)}",
        f"list-order: distance={l.distance} time={fmt(l.time)}",
        f"saving={comparison.saving:.1f}%",
    ]
