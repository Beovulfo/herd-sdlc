"""Seeded benchmark: optimized route against the list-order route over generated stores."""

import random
from dataclasses import dataclass

from .layouts import KINDS, make_store_data
from .simulate import compare
from .store import parse_map

SIZES = ((40, 30), (60, 40))
TARGET_SAVING = 30.0


@dataclass(frozen=True)
class Scenario:
    name: str
    items: int
    optimized_time: float
    listorder_time: float
    saving: float


def run(n_scenarios=40, seed=1, speed=1.0, pick_seconds=5.0):
    rng = random.Random(seed)
    results = []
    for i in range(n_scenarios):
        kind = KINDS[i % len(KINDS)]
        width, height = rng.choice(SIZES)
        n_items = rng.randint(8, 15)
        store = parse_map(make_store_data(kind, width, height, max(60, width * height // 12), rng))
        n_items = min(n_items, len(store.pick))
        ids = rng.sample(sorted(store.pick), n_items)  # customer order is random
        result = compare(store, ids, speed, pick_seconds)
        results.append(Scenario(f"{i + 1}:{kind}:{width}x{height}", n_items,
                                result.optimized.time, result.listorder.time, result.saving))
    return results


def mean_saving(results):
    return sum(r.saving for r in results) / len(results)
