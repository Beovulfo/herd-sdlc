"""Route planning for one basket: list-order baseline vs optimized route.

Both routes start at the entrance, visit every product's access cell once and end at
a checkout. The baseline visits products in the customer's list order and ends at the
checkout nearest to the last product. The optimized route is the best found by the
solver over all reachable checkouts (the list-order path is one of its starting points,
so it is never worse than the baseline).
"""
from __future__ import annotations

from dataclasses import dataclass

from .pathing import UNREACHABLE, WalkDistances
from .solver import path_cost, solve_path
from .store import Product, Store


@dataclass(frozen=True)
class Stop:
    label: str
    cell: int
    kind: str  # "start" | "pick" | "checkout"


@dataclass
class RoutePlan:
    name: str
    stops: list
    distance_cells: float  # planned walking distance, in grid cells


@dataclass
class _Network:
    cells: list
    labels: list
    kinds: list
    D: list
    n_picks: int


def _network(store: Store, dist: WalkDistances, items: list) -> _Network:
    start = store.entrances[0]
    field = dist.field(start)
    for p in items:
        if field[p.access] == UNREACHABLE:
            raise ValueError(f"product {p.pid} ({p.name}) cannot be reached from the entrance")
    checkouts = [c for c in store.checkouts if field[c] != UNREACHABLE]
    if not checkouts:
        raise ValueError("no checkout is reachable from the entrance")
    cells = [start] + [p.access for p in items] + checkouts
    labels = ["START"] + [p.pid for p in items] + [f"CHECKOUT{store.xy(c)}" for c in checkouts]
    kinds = ["start"] + ["pick"] * len(items) + ["checkout"] * len(checkouts)
    return _Network(cells, labels, kinds, dist.matrix(cells), len(items))


def _make_plan(name: str, order: list, net: _Network) -> RoutePlan:
    stops = [Stop(net.labels[k], net.cells[k], net.kinds[k]) for k in order]
    return RoutePlan(name, stops, path_cost(net.D, order))


def plan_list_order(store: Store, dist: WalkDistances, items: list[Product]) -> RoutePlan:
    net = _network(store, dist, items)
    n = net.n_picks
    end = min(range(n + 1, len(net.cells)), key=lambda c: (net.D[n][c], c))
    order = list(range(0, n + 1)) + [end]
    return _make_plan("list-order", order, net)


def plan_optimized(store: Store, dist: WalkDistances, items: list[Product],
                   iterations: int = 300, seed: int = 1) -> RoutePlan:
    net = _network(store, dist, items)
    n = net.n_picks
    picks = list(range(1, n + 1))
    best = None
    for end in range(n + 1, len(net.cells)):
        initial = list(range(0, n + 1)) + [end]
        path, cost = solve_path(net.D, 0, picks, end, iterations=iterations, seed=seed, initial=initial)
        if best is None or cost < best[1] - 1e-9:
            best = (path, cost)
    return _make_plan("optimized", best[0], net)
