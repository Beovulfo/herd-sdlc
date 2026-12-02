"""Builds the list-order baseline and the optimised route, and compares them."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .pathing import PathFinder
from .simulator import Simulator
from .solver import optimize_order, path_cost
from .store import Product, Store


@dataclass(frozen=True)
class Plan:
    label: str
    stops: list[Product]     # visiting order, excluding entrance and checkout
    distance_m: float        # planned walking distance
    time_s: float            # planned time-to-prepare (walk + picks)


@dataclass(frozen=True)
class Comparison:
    baseline: Plan
    optimized: Plan

    @property
    def time_saving_pct(self) -> float:
        return 100.0 * (self.baseline.time_s - self.optimized.time_s) / self.baseline.time_s

    @property
    def distance_saving_pct(self) -> float:
        if self.baseline.distance_m == 0:
            return 0.0
        return 100.0 * (self.baseline.distance_m - self.optimized.distance_m) / self.baseline.distance_m


def _make_plan(
    label: str,
    store: Store,
    pf: PathFinder,
    sim: Simulator,
    products: Sequence[Product],
    sequence: list[int],
    matrix: list[list[float]],
) -> Plan:
    stops = [products[k - 1] for k in sequence[1:-1]]
    dist = path_cost(matrix, sequence)
    time_s = dist / sim.walk + len(stops) * sim.pick
    return Plan(label, stops, dist, time_s)


def build_plans(
    store: Store,
    pf: PathFinder,
    sim: Simulator,
    products: Sequence[Product],
) -> Comparison:
    points = [store.entrance] + [store.pick_point(p) for p in products] + [store.checkout]
    matrix = pf.matrix(points)
    n = len(products)

    list_order = list(range(n + 2))
    baseline = _make_plan("list-order", store, pf, sim, products, list_order, matrix)

    optimised_seq = optimize_order(matrix, n)
    # Never report something worse than the customer's own order.
    if path_cost(matrix, optimised_seq) > path_cost(matrix, list_order):
        optimised_seq = list_order
    optimized = _make_plan("optimized", store, pf, sim, products, optimised_seq, matrix)
    return Comparison(baseline=baseline, optimized=optimized)
