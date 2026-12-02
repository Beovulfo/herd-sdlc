"""Benchmark: list-order vs optimised route over many random supermarkets.

Store sizes cycle through small / medium / very large layouts. Each scenario
draws a random basket of 8-40 products. Both routes use the same walking
model and the same simulator, so only the visiting order differs.
"""
from __future__ import annotations

import random
import statistics
import time

from .layouts import random_order, random_store
from .pathing import PathFinder
from .planner import build_plans
from .simulator import Simulator
from .store import parse_order

SIZES = [
    ("small", 30.0, 20.0, 0.5),
    ("medium", 60.0, 40.0, 0.5),
    ("very large", 120.0, 90.0, 1.0),
]


def run_benchmark(
    scenarios: int,
    seed: int,
    walk_speed: float,
    pick_time: float,
    target: float,
) -> int:
    rows = []
    for i in range(scenarios):
        label, width, height, cell = SIZES[i % len(SIZES)]
        t0 = time.perf_counter()
        store = random_store(seed + i, width, height, cell)
        rng = random.Random(seed + 1000 + i)
        n_items = rng.randint(8, 40)
        products = parse_order(store, random_order(store, rng, n_items))
        pf = PathFinder(store)
        sim = Simulator(store, pf, walk_speed_mps=walk_speed, pick_time_s=pick_time)
        cmp = build_plans(store, pf, sim, products)
        elapsed = time.perf_counter() - t0
        rows.append(
            (
                i + 1, label, len(products),
                cmp.baseline.time_s, cmp.optimized.time_s, cmp.time_saving_pct,
                cmp.baseline.distance_m, cmp.optimized.distance_m, cmp.distance_saving_pct,
                elapsed,
            )
        )
        print(f"  scenario {i + 1:>2} [{label:<10}] items={len(products):>2}", flush=True)

    print()
    header = f"{'#':>3} {'size':<11}{'items':>6}{'list s':>9}{'opt s':>9}{'time %':>8}{'list m':>9}{'opt m':>9}{'dist %':>8}{'calc s':>8}"
    print(header)
    print("-" * len(header))
    for r in rows:
        print(
            f"{r[0]:>3} {r[1]:<11}{r[2]:>6}{r[3]:>9.1f}{r[4]:>9.1f}{r[5]:>8.1f}"
            f"{r[6]:>9.1f}{r[7]:>9.1f}{r[8]:>8.1f}{r[9]:>8.2f}"
        )

    time_savings = [r[5] for r in rows]
    dist_savings = [r[8] for r in rows]
    passing = sum(1 for s in time_savings if s >= target)
    print()
    print(f"time-to-prepare saving: mean {statistics.mean(time_savings):.1f}%  "
          f"median {statistics.median(time_savings):.1f}%  "
          f"min {min(time_savings):.1f}%  max {max(time_savings):.1f}%")
    print(f"distance saving:        mean {statistics.mean(dist_savings):.1f}%  "
          f"median {statistics.median(dist_savings):.1f}%")
    print(f"scenarios with >= {target:.0f}% time saving: {passing}/{len(rows)}")
    return 0
