import itertools
import math
import random
import unittest

from routeopt.generate import generate_store
from routeopt.planner import DistanceOracle, assign_cells, plan_routes, solve_order, _candidates, _node_matrix
from routeopt.simulate import BasketSimulator
from routeopt.store import Product, Store, parse_shopping_list

OPEN_MAP = [
    "#########",
    "#S......#",
    "#.###...#",
    "#.#.....#",
    "#.#....C#",
    "#########",
]


def _store(layout, products, checkout=None, entrance=None):
    return Store("t", layout, 0.5, entrance or (1, 1), products, checkout)


class StoreTests(unittest.TestCase):
    def test_straight_path_uses_octile_cost(self):
        st = _store(["#####", "#...#", "#####"], [], entrance=(1, 1))
        d, path = st.shortest_path((1, 1), (1, 3))
        self.assertEqual(path[0], (1, 1))
        self.assertEqual(path[-1], (1, 3))
        self.assertAlmostEqual(d, 2 * 0.5)

    def test_obstacle_forces_detour(self):
        # Wall at column 2 for rows 1-2; the only way to (1,3) is down and around.
        st = _store(["#####", "#.#.#", "#.#.#", "#...#", "#####"], [], entrance=(1, 1))
        d, path = st.shortest_path((1, 1), (1, 3))
        self.assertTrue(all(st.is_free(c) for c in path))
        self.assertIn((3, 2), path)
        # (1,1)->(2,1)->(3,1)->(3,2)->(3,3)->(2,3)->(1,3): 6 orthogonal steps of 0.5 m.
        # The diagonal (2,1)->(3,2) is forbidden by the no-corner-cutting rule.
        self.assertAlmostEqual(d, 6 * 0.5)

    def test_no_corner_cutting(self):
        # (1,1)->(2,2) diagonal would cut the corner between two blocked cells.
        st = _store(["####", "#.##", "##.#", "####"], [], entrance=(1, 1))
        d, path = st.shortest_path((1, 1), (2, 2))
        self.assertEqual(d, math.inf)
        self.assertEqual(path, [])

    def test_unreachable_is_reported(self):
        st = _store(["#####", "#.#.#", "#####"], [], entrance=(1, 1))
        self.assertEqual(st.shortest_path((1, 1), (1, 3))[0], math.inf)

    def test_access_cells_are_walkable_neighbours(self):
        p = Product("X", "shelf item", (2, 2))  # fixture cell inside a block
        st = _store(["#####", "#...#", "#.#.#", "#...#", "#####"], [p], entrance=(1, 1))
        acc = st.access_cells("X")
        self.assertEqual(set(acc), {(1, 2), (3, 2), (2, 1), (2, 3)})

    def test_product_on_unreachable_fixture_raises(self):
        p = Product("X", "walled", (1, 3))  # all four neighbours blocked
        with self.assertRaises(ValueError):
            _store(["#######", "#.#####", "#######"], [p], entrance=(1, 1))

    def test_shopping_list_parsing(self):
        p1 = Product("P1", "Milk", (1, 1))
        p2 = Product("P2", "Eggs", (1, 2))
        st = _store(["#####", "#..##", "#####"], [p1, p2], entrance=(1, 1))
        picks = parse_shopping_list("# list\nP2:Eggs\n\nP1:Milk\n", st)
        self.assertEqual([p.id for p in picks], ["P2", "P1"])
        with self.assertRaisesRegex(ValueError, "P9"):
            parse_shopping_list("P9:nothing", st)


class OptimizerTests(unittest.TestCase):
    def _brute_force_best(self, store, products):
        cands = _candidates(store, products)
        oracle = DistanceOracle(store, {c for layer in cands for c in layer})
        m = _node_matrix(oracle, cands)
        n = len(products) + 2
        best = math.inf
        for perm in itertools.permutations(range(1, n - 1)):
            seq = [0, *perm, n - 1]
            _, total = assign_cells(oracle, cands, seq)
            best = min(best, total)
        return best

    def test_heuristic_matches_brute_force_on_small_instances(self):
        rng = random.Random(3)
        worst = 0.0
        for seed in range(12):
            d = generate_store(seed=seed, width=30, height=20, n_products=60, islands=3, pillars=4)
            st = Store.from_dict(d)
            k = rng.randint(3, 7)
            products = [st.products[i] for i in rng.sample(list(st.products), k)]
            base, opt = plan_routes(st, products)
            best = self._brute_force_best(st, products)
            self.assertLessEqual(opt.distance_m, base.distance_m + 1e-6)
            worst = max(worst, opt.distance_m / best - 1.0)
        # Local search is not guaranteed optimal; on these small cases it should be very close.
        self.assertLessEqual(worst, 0.05, f"optimizer worst gap vs brute force: {worst:.3%}")

    def test_legs_are_valid_walkable_paths_and_distance_adds_up(self):
        d = generate_store(seed=5, width=60, height=40, n_products=200)
        st = Store.from_dict(d)
        products = list(st.products.values())[:25]
        base, opt = plan_routes(st, products)
        for route in (base, opt):
            self.assertEqual(len(route.legs), len(products) + 1)
            total = 0.0
            for leg in route.legs:
                self.assertTrue(all(st.is_free(c) for c in leg))
                for a, b in zip(leg, leg[1:]):
                    self.assertLessEqual(max(abs(a[0] - b[0]), abs(a[1] - b[1])), 1)
                total += st.path_length_m(leg)
            self.assertAlmostEqual(total, route.distance_m, places=6)
            # Each pick cell is adjacent to its product's fixture.
            for pick, cell in zip(route.picks, route.pick_cells):
                self.assertIn(cell, st.access_cells(pick.id))
        self.assertEqual(sorted(p.id for p in opt.picks), sorted(p.id for p in base.picks))

    def test_optimized_never_worse_than_list_order_on_many_lists(self):
        d = generate_store(seed=11, width=60, height=40, n_products=200)
        st = Store.from_dict(d)
        rng = random.Random(0)
        for _ in range(15):
            products = [st.products[i] for i in rng.sample(list(st.products), 20)]
            base, opt = plan_routes(st, products)
            self.assertLessEqual(opt.distance_m, base.distance_m + 1e-6)


class SimulationTests(unittest.TestCase):
    def test_kpis_match_plan(self):
        d = generate_store(seed=2, width=40, height=30, n_products=120)
        st = Store.from_dict(d)
        products = list(st.products.values())[:10]
        base, opt = plan_routes(st, products)
        sim = BasketSimulator(st, walk_speed_mps=1.2, pick_time_s=6.0)
        res = sim.run(opt)
        self.assertAlmostEqual(res.distance_m, opt.distance_m, places=6)
        self.assertAlmostEqual(res.walk_time_s, opt.distance_m / 1.2, places=6)
        self.assertAlmostEqual(res.time_to_prepare_s, opt.distance_m / 1.2 + 10 * 6.0, places=6)
        self.assertEqual(len(res.pick_log), 10)
        self.assertEqual(res.events[-1].kind, "ready")
        self.assertEqual(res.events[-1].remaining, 0)
        # time and distance are monotonically non-decreasing
        self.assertTrue(all(a.t_s <= b.t_s and a.distance_m <= b.distance_m
                            for a, b in zip(res.events, res.events[1:])))


if __name__ == "__main__":
    unittest.main()
