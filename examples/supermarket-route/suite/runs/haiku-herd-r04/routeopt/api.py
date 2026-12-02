"""Plan the picking route, then simulate it one event at a time."""

from __future__ import annotations

from dataclasses import dataclass

from .search import bfs, walk_path
from .solve import best_order, tour_len
from .store import RouteError, parse_list, parse_map

LIST_ROUTE = "list-order"
OPTIMIZED_ROUTE = "optimized"


@dataclass
class Plan:
    store: object
    pids: list  # requested product IDs, in list order (pick i is pids[i-1] at stop i)
    stops: list  # stops[0] = start cell; stops[i] = access cell of pids[i-1]
    dist: list  # dist[i][j] = steps between stops i and j
    list_order: list  # stop indices in list order
    best: list  # stop indices in the optimized order


def access_cell(store, product, reach) -> int:
    """The cell a picker stands on to take a product: the product's own cell if walkable,
    else the first walkable neighbour (up, down, left, right) that the start can reach."""
    cell = store.index(product.row, product.col)
    if store.walk[cell]:
        candidates = [cell]
    else:
        candidates = [nb for nb in store.neighbours(cell) if store.walk[nb]]
    for c in candidates:
        if reach[c] >= 0:
            return c
    raise RouteError(f"product {product.pid} ({product.name}) cannot be reached from the start")


def prepare(map_text: str, list_text: str, map_source: str = "map", list_source: str = "list") -> Plan:
    store = parse_map(map_text, map_source)
    pids = parse_list(list_text, store.products, list_source)
    reach, _ = bfs(store, store.start)
    stops = [store.start] + [access_cell(store, store.products[pid], reach) for pid in pids]
    n = len(stops)
    dist = [[0] * n for _ in range(n)]
    for j in range(1, n):
        dist[0][j] = dist[j][0] = reach[stops[j]]
    for i in range(1, n):
        later = stops[i + 1:]
        if later:
            d, _ = bfs(store, stops[i], later)
            for j in range(i + 1, n):
                dist[i][j] = dist[j][i] = d[stops[j]]
    list_order = list(range(1, n))
    best = best_order(dist, list_order)
    return Plan(store, pids, stops, dist, list_order, best)


def _pos(store, cell):
    row, col = divmod(cell, store.cols)
    return [row, col]


def route_events(plan: Plan, which: str, step_s: float = 1.0, pick_s: float = 5.0):
    """Yield one event per step: start, each one-cell move, each pick, then end.

    Each event carries the running distance (cells walked) and time (seconds).
    """
    if which == LIST_ROUTE:
        order = plan.list_order
    elif which == OPTIMIZED_ROUTE:
        order = plan.best
    else:
        raise ValueError(f"unknown route {which!r}")
    store = plan.store
    cur = plan.stops[0]
    dist = 0
    time_s = 0.0
    step = 0
    yield {"route": which, "event": "start", "step": step, "distance": dist,
           "time_s": round(time_s, 6), "position": _pos(store, cur)}
    for stop in list(order) + [0]:
        target = plan.stops[stop]
        if cur != target:
            _, parent = bfs(store, cur, {target})
            for cell in walk_path(parent, cur, target):
                dist += 1
                time_s += step_s
                step += 1
                cur = cell
                yield {"route": which, "event": "move", "step": step, "distance": dist,
                       "time_s": round(time_s, 6), "position": _pos(store, cur)}
        if stop:
            time_s += pick_s
            step += 1
            yield {"route": which, "event": "pick", "step": step, "item": plan.pids[stop - 1],
                   "name": store.products[plan.pids[stop - 1]].name, "distance": dist,
                   "time_s": round(time_s, 6), "position": _pos(store, cur)}
    yield {"route": which, "event": "end", "step": step, "distance": dist,
           "time_s": round(time_s, 6), "position": _pos(store, cur)}


def route_totals(plan: Plan, which: str, step_s: float = 1.0, pick_s: float = 5.0) -> dict:
    """Run the whole route and return its end event (final distance and time)."""
    last = None
    for event in route_events(plan, which, step_s, pick_s):
        last = event
    return last


def summary_lines(list_end: dict, opt_end: dict) -> list:
    list_time = list_end["time_s"]
    opt_time = opt_end["time_s"]
    saving = (list_time - opt_time) / list_time * 100 if list_time > 0 else 0.0
    return [
        f"{LIST_ROUTE}: distance={list_end['distance']} time={list_time:.1f}",
        f"{OPTIMIZED_ROUTE}: distance={opt_end['distance']} time={opt_time:.1f}",
        f"saving: {saving:.1f}%",
    ]


def solve_text(map_text: str, list_text: str, step_s: float = 1.0, pick_s: float = 5.0):
    """Plan and total both routes. Returns (plan, list_end, optimized_end)."""
    plan = prepare(map_text, list_text)
    return (plan,
            route_totals(plan, LIST_ROUTE, step_s, pick_s),
            route_totals(plan, OPTIMIZED_ROUTE, step_s, pick_s))
