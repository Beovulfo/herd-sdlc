"""Benchmark: optimized vs list-order over many generated stores and random lists.

For each store and list size, a random shopping list is generated. The list
order stands in for the customer's order, which is unrelated to store layout.
Both routes are planned once; walking distance does not depend on pick time,
so the simulator is re-run for each pick-time setting.
"""

from __future__ import annotations

import random
import statistics
import time

from .generate import generate_store, random_shopping_list
from .planner import plan_routes
from .simulate import BasketSimulator, saving_pct
from .store import Store, parse_shopping_list


def run_benchmark(
    n_stores: int,
    item_counts: list[int],
    width: int,
    height: int,
    n_products: int,
    walk_speed: float,
    pick_times: list[float],
    seed0: int,
    lists_per_store: int = 1,
) -> list[dict]:
    rows: list[dict] = []
    for s in range(n_stores):
        seed = seed0 + s
        store = Store.from_dict(generate_store(seed=seed, width=width, height=height, n_products=n_products))
        rng = random.Random(seed)
        for k in item_counts:
            for _ in range(lists_per_store):
                ids = random_shopping_list(store, k, rng)
                products = [store.products[i] for i in ids]
                t0 = time.perf_counter()
                base, opt = plan_routes(store, products)
                plan_s = time.perf_counter() - t0
                for pt in pick_times:
                    sim = BasketSimulator(store, walk_speed_mps=walk_speed, pick_time_s=pt)
                    rb = sim.run(base)
                    ro = sim.run(opt)
                    rows.append({
                        "store_seed": seed,
                        "items": len(products),
                        "pick_time_s": pt,
                        "time_base_s": rb.time_to_prepare_s,
                        "time_opt_s": ro.time_to_prepare_s,
                        "dist_base_m": rb.distance_m,
                        "dist_opt_m": ro.distance_m,
                        "time_saving_pct": saving_pct(rb.time_to_prepare_s, ro.time_to_prepare_s),
                        "dist_saving_pct": saving_pct(rb.distance_m, ro.distance_m),
                        "plan_s": plan_s,
                    })
    return rows


def _pct(values: list[float], q: float) -> float:
    v = sorted(values)
    idx = max(0, min(len(v) - 1, int(round(q * (len(v) - 1)))))
    return v[idx]


def print_report(rows: list[dict], pick_times: list[float], item_counts: list[int]) -> None:
    print(f"{'items':>5} {'pick s':>6} {'n':>4} | {'time saving %':^33} | {'dist saving %':^22} | {'>=30% time':>10} | {'plan ms':>8}")
    print(f"{'':>5} {'':>6} {'':>4} | {'mean':>8} {'median':>8} {'p10':>8} {'min':>8} | {'mean':>8} {'median':>8} | {'':>10} | {'mean':>8}")
    print("-" * 104)
    for k in item_counts:
        for pt in pick_times:
            sel = [r for r in rows if r["items"] == k and r["pick_time_s"] == pt]
            if not sel:
                continue
            ts = [r["time_saving_pct"] for r in sel]
            ds = [r["dist_saving_pct"] for r in sel]
            hit = sum(1 for x in ts if x >= 30.0) / len(ts) * 100
            plan = statistics.mean(r["plan_s"] for r in sel) * 1000
            print(f"{k:>5} {pt:>6.1f} {len(sel):>4} | {statistics.mean(ts):>8.1f} {statistics.median(ts):>8.1f} "
                  f"{_pct(ts, 0.10):>8.1f} {min(ts):>8.1f} | {statistics.mean(ds):>8.1f} "
                  f"{statistics.median(ds):>8.1f} | {hit:>9.0f}% | {plan:>8.0f}")
