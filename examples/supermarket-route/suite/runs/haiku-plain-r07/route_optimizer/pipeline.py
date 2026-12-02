"""End-to-end: shopping list -> optimised route -> simulated KPIs vs list-order route."""
from __future__ import annotations

import time
from dataclasses import dataclass

from .routing import distance_matrix, optimal_order, route_cost
from .simulator import RunResult, SimParams, Stop, run_simulation
from .store import StoreMap

TARGET_TIME_SAVING_PCT = 30.0


@dataclass
class Comparison:
    baseline: RunResult  # products in the order the customer listed them
    optimized: RunResult
    plan_time_s: float  # wall-clock time the optimiser needed
    planned_baseline_m: float  # distance predicted by the distance matrix
    planned_optimized_m: float

    @property
    def time_saving_pct(self) -> float:
        return _saving(self.baseline.time_to_prepare_s, self.optimized.time_to_prepare_s)

    @property
    def distance_saving_pct(self) -> float:
        return _saving(self.baseline.distance_m, self.optimized.distance_m)

    @property
    def meets_target(self) -> bool:
        return self.time_saving_pct >= TARGET_TIME_SAVING_PCT


def _saving(base: float, opt: float) -> float:
    return 0.0 if base <= 0 else 100.0 * (base - opt) / base


def build_stops(store: StoreMap, product_ids: list[str]) -> list[Stop]:
    """Entrance, then one stop per product (in the given order), then packing."""
    unknown = [p for p in product_ids if p not in store.products]
    if unknown:
        raise ValueError(f"products not localised on this map: {', '.join(unknown)}")
    stops = [Stop(store.entrance, None, "entrance")]
    for pid in product_ids:
        stops.append(Stop(store.pick_cell(pid), pid, store.products[pid].short_name))
    stops.append(Stop(store.packing_point, None, "packing point"))
    return stops


def compare_routes(
    store: StoreMap,
    product_ids: list[str],
    params: SimParams = SimParams(),
    restarts: int = 8,
    seed: int = 0,
    on_baseline_snapshot=None,
    on_optimized_snapshot=None,
    speed: float | None = None,
) -> Comparison:
    if not product_ids:
        raise ValueError("the shopping list is empty")
    stops = build_stops(store, product_ids)
    mat = distance_matrix(store, [s.cell for s in stops])

    t0 = time.perf_counter()
    # Node 0 = entrance, last node = packing point, nodes 1..n = products
    order = optimal_order(mat, restarts=restarts, seed=seed)
    plan_time = time.perf_counter() - t0

    identity = list(range(len(stops)))
    baseline_stops = [stops[i] for i in identity]
    optimized_stops = [stops[i] for i in order]

    baseline = run_simulation(
        store, baseline_stops, params, "list-order", on_baseline_snapshot, speed
    )
    optimized = run_simulation(
        store, optimized_stops, params, "optimized", on_optimized_snapshot, speed
    )
    return Comparison(
        baseline=baseline,
        optimized=optimized,
        plan_time_s=plan_time,
        planned_baseline_m=route_cost(mat, identity),
        planned_optimized_m=route_cost(mat, order),
    )
