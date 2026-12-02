"""C1: works on any layout. Every requested product is visited once over walkable cells,
and the exact solver matches brute force on small lists."""

import itertools
import random
import unittest

from routeopt.grid import Grid
from routeopt.layouts import KINDS, make_store_data
from routeopt.planner import build_costs, optimize_order
from routeopt.simulate import walk
from routeopt.store import parse_map


class LayoutTest(unittest.TestCase):
    def test_every_layout_family_gives_valid_complete_route(self):
        for kind in KINDS:
            for seed in range(3):
                rng = random.Random(seed)
                data = make_store_data(kind, 24, 18, 60, rng)
                store = parse_map(data)
                ids = rng.sample(sorted(store.pick), 6)
                order = [ids[i] for i in optimize_order(build_costs(store, ids))]
                route = walk(store, order, 1.0, 5.0, "optimized")
                self.assertEqual(sorted(order), sorted(ids), f"{kind} seed {seed}")
                picked = [s.item for s in route.steps if s.action == "pick"]
                self.assertEqual(picked, order, f"{kind} seed {seed}")
                # every step is a single-cell move onto a walkable cell next to the previous one
                prev = store.grid.xy(store.start)
                for step in route.steps:
                    if step.action == "move":
                        self.assertTrue(store.grid.open[store.grid.index(*step.cell)])
                        self.assertEqual(abs(step.cell[0] - prev[0]) + abs(step.cell[1] - prev[1]), 1)
                    prev = step.cell

    def test_exact_solver_matches_brute_force(self):
        checked = 0
        for seed in range(15):
            rng = random.Random(seed)
            store = parse_map(make_store_data("random", 12, 9, 40, rng))
            if len(store.pick) < 6:  # random obstacles can cut the start into a tiny pocket
                continue
            checked += 1
            ids = rng.sample(sorted(store.pick), 6)
            costs = build_costs(store, ids)
            best = min(costs.cost(list(p)) for p in itertools.permutations(range(len(ids))))
            self.assertEqual(costs.cost(optimize_order(costs)), best, f"seed {seed}")
        self.assertGreaterEqual(checked, 10)


if __name__ == "__main__":
    unittest.main()
