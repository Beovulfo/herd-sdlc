import itertools
import math
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from supermarket_route import (  # noqa: E402
    PathFinder, Product, Simulator, Store, build_plans, optimize_order,
    parse_order, path_cost, random_order, random_store,
)
from supermarket_route.solver import solve_exact, solve_heuristic  # noqa: E402


def open_store(rows, products=(), cell=1.0):
    return Store("t", cell, rows, list(products))


class StoreTests(unittest.TestCase):
    def test_pick_point_uses_adjacent_aisle_for_shelf(self):
        s = open_store(["E..C", ".##.", "...."], [Product("A", "a", 1, 1)])
        self.assertEqual(s.pick_point(s.products["A"]), (1, 0))  # N neighbour

    def test_rejects_bad_maps(self):
        with self.assertRaises(ValueError):
            Store("t", 1.0, ["..", "..."], [])          # ragged
        with self.assertRaises(ValueError):
            Store("t", 1.0, ["..C"], [])                 # no entrance
        with self.assertRaises(ValueError):
            Store("t", 1.0, ["E.."], [])                 # no checkout

    def test_parse_order_accepts_id_colon_name_and_rejects_unknown(self):
        s = open_store(["E.C"], [Product("P1", "Milk", 1, 0)])
        self.assertEqual(parse_order(s, ["P1:Milk"])[0].id, "P1")
        with self.assertRaises(KeyError):
            parse_order(s, ["P9:Ghost"])
        with self.assertRaises(ValueError):
            parse_order(s, ["P1:Milk", "P1:Milk"])


class PathTests(unittest.TestCase):
    def test_open_grid_distance(self):
        s = open_store(["E....", ".....", "....C"], cell=0.5)
        pf = PathFinder(s)
        self.assertAlmostEqual(pf.distance_m((0, 0), (4, 0)), 2.0)
        self.assertAlmostEqual(pf.distance_m((0, 0), (1, 1)), 0.5 * math.sqrt(2))

    def test_no_corner_cutting_around_a_wall(self):
        # (0,1)->(1,2) is a diagonal past the shelf at (1,1): forbidden.
        s = open_store(["E#.", ".#.", "..C"])
        pf = PathFinder(s)
        path = pf.cell_path((0, 0), (2, 2))
        for a, b in zip(path, path[1:]):
            self.assertTrue(s.is_walkable(*a) and s.is_walkable(*b))
            if a[0] != b[0] and a[1] != b[1]:
                self.assertTrue(s.is_walkable(a[0], b[1]) and s.is_walkable(b[0], a[1]))
        self.assertAlmostEqual(pf.distance_m((0, 0), (2, 2)), 4.0)

    def test_unreachable_raises(self):
        s = open_store(["E#C"])
        pf = PathFinder(s)
        from supermarket_route.pathing import Unreachable
        with self.assertRaises(Unreachable):
            pf.distance_m((0, 0), (2, 0))


class SolverTests(unittest.TestCase):
    def _random_matrix(self, n, seed):
        rng = random.Random(seed)
        pts = [(rng.random(), rng.random()) for _ in range(n + 2)]
        return [[math.dist(a, b) for b in pts] for a in pts]

    def test_exact_matches_brute_force(self):
        for seed in range(5):
            n = 5
            d = self._random_matrix(n, seed)
            best = min(
                path_cost(d, [0, *perm, n + 1])
                for perm in itertools.permutations(range(1, n + 1))
            )
            self.assertAlmostEqual(path_cost(d, solve_exact(d, n)), best, places=9)

    def test_heuristic_close_to_exact_on_small_instances(self):
        for seed in range(5):
            n = 8
            d = self._random_matrix(n, seed)
            exact = path_cost(d, solve_exact(d, n))
            heur = path_cost(d, solve_heuristic(d, n))
            self.assertLessEqual(heur, exact * 1.05)

    def test_sequences_are_valid(self):
        d = self._random_matrix(25, 3)
        seq = optimize_order(d, 25)
        self.assertEqual(seq[0], 0)
        self.assertEqual(seq[-1], 26)
        self.assertEqual(sorted(seq[1:-1]), list(range(1, 26)))


class PlanAndSimTests(unittest.TestCase):
    def setUp(self):
        self.store = random_store(seed=11, width_m=30, height_m=20, cell_size_m=0.5)
        self.pf = PathFinder(self.store)
        self.sim = Simulator(self.store, self.pf)
        rng = random.Random(5)
        self.products = parse_order(self.store, random_order(self.store, rng, 12))

    def test_optimised_never_worse_than_list_order(self):
        cmp = build_plans(self.store, self.pf, self.sim, self.products)
        self.assertLessEqual(cmp.optimized.distance_m, cmp.baseline.distance_m + 1e-9)
        self.assertGreaterEqual(cmp.time_saving_pct, 0.0)

    def test_simulated_kpis_match_plan(self):
        cmp = build_plans(self.store, self.pf, self.sim, self.products)
        for plan in (cmp.baseline, cmp.optimized):
            kpis = self.sim.run(plan.stops)
            self.assertAlmostEqual(kpis.distance_m, plan.distance_m, places=6)
            self.assertAlmostEqual(kpis.time_to_prepare_s, plan.time_s, places=6)
            self.assertEqual(kpis.items_picked, len(self.products))

    def test_events_are_monotonic_and_end_at_checkout(self):
        cmp = build_plans(self.store, self.pf, self.sim, self.products)
        events = list(self.sim.events(cmp.optimized.stops))
        times = [e.t for e in events]
        self.assertEqual(times, sorted(times))
        self.assertEqual(events[-1].kind, "ready")
        self.assertEqual(events[-1].cell, self.store.checkout)

    def test_empty_basket(self):
        kpis = self.sim.run([])
        self.assertEqual(kpis.items_picked, 0)
        self.assertAlmostEqual(kpis.distance_m, self.pf.distance_m(self.store.entrance, self.store.checkout))


if __name__ == "__main__":
    unittest.main()
