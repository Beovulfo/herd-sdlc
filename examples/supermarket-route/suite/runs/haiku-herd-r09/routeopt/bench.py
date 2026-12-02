"""Fixed benchmark scenario set: seeds 0-29, ten per layout family.

Each scenario: a generated store (rows 20-120, cols 30-200, 80 products) and a
customer list of 15-40 products in random order. Saving = (list time - optimized
time) / list time, from the simulated traces.
"""

import random

from .gen import FAMILIES, generate
from .mapio import parse_map, resolve_list, parse_list_lines
from .sim import compare, saving_fraction

SEEDS = range(30)


def scenario(seed):
    family = FAMILIES[seed // 10]
    size_rng = random.Random(seed * 7919 + 1)
    rows = size_rng.randint(20, 120)
    cols = size_rng.randint(30, 200)
    n_requested = size_rng.randint(15, 40)
    text, requested = generate(family, rows, cols, 80, seed, n_requested=n_requested)
    return family, text, requested


def run_scenario(seed):
    family, text, requested = scenario(seed)
    store = parse_map(text)
    products = resolve_list(parse_list_lines("\n".join(requested)), store)
    _, _, _, kl, ko = compare(store, products)
    return {
        "seed": seed,
        "family": family,
        "items": len(products),
        "list_time": kl.time_s,
        "opt_time": ko.time_s,
        "list_distance": kl.distance_m,
        "opt_distance": ko.distance_m,
        "saving": saving_fraction(kl, ko),
    }


def run_benchmark(seeds=SEEDS):
    rows = [run_scenario(seed) for seed in seeds]
    family_means = {}
    family_counts = {}
    for family in FAMILIES:
        sel = [r["saving"] for r in rows if r["family"] == family]
        if sel:
            family_means[family] = sum(sel) / len(sel)
            family_counts[family] = len(sel)
    overall = sum(r["saving"] for r in rows) / len(rows)
    return {
        "rows": rows,
        "family_means": family_means,
        "family_counts": family_counts,
        "overall": overall,
        "count": len(rows),
    }
