"""Compares list-order vs optimised routes over many random baskets."""

from __future__ import annotations

import csv
import random
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .planner import plan_aisle_sorted, plan_list_order, plan_optimised
from .simulator import simulate
from .store import StoreMap


@dataclass
class BasketResult:
    basket_size: int
    time_list_s: float
    time_opt_s: float
    dist_list_m: float
    dist_opt_m: float
    time_sorted_s: float

    @property
    def time_saving_pct(self) -> float:
        return 100.0 * (self.time_list_s - self.time_opt_s) / self.time_list_s

    @property
    def distance_saving_pct(self) -> float:
        return 100.0 * (self.dist_list_m - self.dist_opt_m) / self.dist_list_m

    @property
    def time_saving_vs_sorted_pct(self) -> float:
        return 100.0 * (self.time_sorted_s - self.time_opt_s) / self.time_sorted_s


def run_benchmark(
    store: StoreMap,
    baskets: int = 50,
    min_items: int = 10,
    max_items: int = 40,
    seed: int = 7,
    walk_speed_mps: float = 1.2,
    pick_time_s: float = 4.0,
    ils_iterations: int = 100,
    on_basket: Optional[Callable[[int, "BasketResult"], None]] = None,
) -> list[BasketResult]:
    rng = random.Random(seed)
    catalogue = [p for p in store.products.values() if store.access_cell(p) is not None]
    results: list[BasketResult] = []
    for trial in range(baskets):
        size = rng.randint(min_items, max_items)
        # rng.sample returns the items in random order: that is the customer's list order.
        basket = rng.sample(catalogue, size)
        baseline = plan_list_order(store, basket)
        sorted_route = plan_aisle_sorted(store, basket)
        optimised = plan_optimised(store, basket, seed=seed + trial, ils_iterations=ils_iterations)
        kb = simulate(store, baseline, walk_speed_mps, pick_time_s)
        ks = simulate(store, sorted_route, walk_speed_mps, pick_time_s)
        ko = simulate(store, optimised, walk_speed_mps, pick_time_s)
        result = BasketResult(
            basket_size=size,
            time_list_s=kb.time_to_prepare_basket_s,
            time_opt_s=ko.time_to_prepare_basket_s,
            dist_list_m=kb.distance_covered_m,
            dist_opt_m=ko.distance_covered_m,
            time_sorted_s=ks.time_to_prepare_basket_s,
        )
        results.append(result)
        if on_basket:
            on_basket(trial, result)
    return results


def summarise(results: list[BasketResult], target_pct: float = 30.0) -> dict:
    savings = [r.time_saving_pct for r in results]
    vs_sorted = [r.time_saving_vs_sorted_pct for r in results]
    dist_savings = [r.distance_saving_pct for r in results]
    return {
        "baskets": len(results),
        "target_pct": target_pct,
        "time_saving_mean_pct": statistics.fmean(savings),
        "time_saving_median_pct": statistics.median(savings),
        "time_saving_min_pct": min(savings),
        "time_saving_max_pct": max(savings),
        "baskets_meeting_target": sum(1 for s in savings if s >= target_pct),
        "aggregate_time_saving_pct": 100.0
        * (sum(r.time_list_s for r in results) - sum(r.time_opt_s for r in results))
        / sum(r.time_list_s for r in results),
        "distance_saving_mean_pct": statistics.fmean(dist_savings),
        "vs_sorted_time_saving_mean_pct": statistics.fmean(vs_sorted),
        "vs_sorted_time_saving_min_pct": min(vs_sorted),
        "vs_sorted_baskets_meeting_target": sum(1 for s in vs_sorted if s >= target_pct),
    }


def write_csv(results: list[BasketResult], path: str | Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow([
            "basket_size", "time_list_s", "time_sorted_s", "time_opt_s", "time_saving_pct",
            "time_saving_vs_sorted_pct", "dist_list_m", "dist_opt_m", "distance_saving_pct",
        ])
        for r in results:
            writer.writerow([
                r.basket_size, f"{r.time_list_s:.1f}", f"{r.time_sorted_s:.1f}", f"{r.time_opt_s:.1f}",
                f"{r.time_saving_pct:.2f}", f"{r.time_saving_vs_sorted_pct:.2f}",
                f"{r.dist_list_m:.1f}", f"{r.dist_opt_m:.1f}", f"{r.distance_saving_pct:.2f}",
            ])
