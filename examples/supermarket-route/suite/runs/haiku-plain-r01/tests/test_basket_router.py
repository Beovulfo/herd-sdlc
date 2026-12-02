import itertools
import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from basket_router import (  # noqa: E402
    MapError, Product, StoreMap, distance_matrix, plan_list_order, plan_optimised,
    resolve_items, simulate,
)
from basket_router.generator import generate_store  # noqa: E402
from basket_router.optimizer import optimise_order, path_cost  # noqa: E402
from basket_router.store import ShoppingItem, parse_shopping_line  # noqa: E402

SQRT2 = math.sqrt(2)


def open_store(rows, products=(), **kw):
    return StoreMap("t", rows, list(products), cell_size_m=1.0, **kw)


class PathfindingTests(unittest.TestCase):
    def test_open_floor_uses_octile_distance(self):
        s = open_store(["....", "....", "....", "....", "E..K"])
        cost, path = s.shortest_path((0, 0), (3, 0))
        self.assertAlmostEqual(cost, 3.0)
        cost, _ = s.shortest_path((0, 0), (3, 3))
        self.assertAlmostEqual(cost, 3 * SQRT2)

    def test_detours_around_wall(self):
        rows = [
            "E.#..",
            "..#..",
            "..#..",
            ".....",
            "...K.",
        ]
        s = open_store(rows)
        cost, path = s.shortest_path((0, 0), (4, 0))
        self.assertTrue(all(s.walkable(c) for c in path))
        self.assertGreater(cost, 4.0)  # must go around the wall, not straight through

    def test_no_diagonal_corner_cutting(self):
        # Only a diagonal gap between two blocked cells: unreachable.
        s = open_store(["E#", "#K"])
        self.assertIsNone(s.shortest_path((0, 0), (1, 1)))

    def test_unreachable_distance_is_inf(self):
        s = open_store(["E#K"])
        self.assertEqual(s.distance_m((0, 0), (2, 0)), math.inf)

    def test_entrance_and_checkout_must_be_walkable(self):
        with self.assertRaises(MapError):
            StoreMap("t", ["#E", "##"], [], entrance=(0, 0))


class ProductAccessTests(unittest.TestCase):
    def test_shelf_product_is_picked_from_adjacent_aisle(self):
        s = open_store(["E..", "###", "..K"], [Product("A", "Apples", 1, 1)])
        cell = s.access_cell(s.products["A"])
        self.assertIsNotNone(cell)
        self.assertTrue(s.walkable(cell))
        self.assertIn(cell, [(1, 0), (1, 2)])

    def test_enclosed_product_is_rejected(self):
        s = open_store(["E.K", "###", "###"], [Product("A", "Apples", 1, 2)])
        with self.assertRaises(MapError):
            resolve_items(s, [ShoppingItem("A", "Apples")])

    def test_unknown_product_is_reported(self):
        s = open_store(["E.K"], [])
        with self.assertRaisesRegex(MapError, "not found in map: X1"):
            resolve_items(s, [ShoppingItem("X1", "")])

    def test_duplicates_are_dropped_with_warning(self):
        s = open_store(["E.K", "###"], [Product("A", "Apples", 1, 1)])
        products, warnings = resolve_items(s, [ShoppingItem("A", ""), ShoppingItem("A", "")])
        self.assertEqual(len(products), 1)
        self.assertTrue(any("duplicate" in w for w in warnings))

    def test_shopping_line_parsing(self):
        item = parse_shopping_line("P00001: Milk 1L")
        self.assertEqual((item.id, item.short_name), ("P00001", "Milk 1L"))
        with self.assertRaises(MapError):
            parse_shopping_line(":no id")


class SolverTests(unittest.TestCase):
    def _random_matrix(self, n, seed):
        rng = random.Random(seed)
        pts = [(rng.uniform(0, 50), rng.uniform(0, 50)) for _ in range(n + 2)]
        return [[math.dist(a, b) for b in pts] for a in pts]

    def test_exact_solver_matches_brute_force(self):
        for seed in range(5):
            n = 6
            d = self._random_matrix(n, seed)
            order = optimise_order(d, n, seed=seed)
            self.assertEqual(sorted(order), list(range(1, n + 1)))
            best = min(path_cost([0, *p, n + 1], d) for p in itertools.permutations(range(1, n + 1)))
            self.assertAlmostEqual(path_cost([0, *order, n + 1], d), best, places=6)

    def test_heuristic_returns_valid_permutation_and_beats_random_order(self):
        n = 30
        d = self._random_matrix(n, 3)
        order = optimise_order(d, n, seed=1, ils_iterations=100)
        self.assertEqual(sorted(order), list(range(1, n + 1)))
        random_cost = path_cost([0, *range(1, n + 1), n + 1], d)
        self.assertLess(path_cost([0, *order, n + 1], d), random_cost)


class PlannerSimulatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = generate_store(width=60, height=40, n_products=120, pillars=20, seed=4)
        cls.store = StoreMap.from_dict(data)
        cls.catalogue = list(cls.store.products.values())

    def test_simulated_distance_matches_planned_length(self):
        basket = random.Random(0).sample(self.catalogue, 12)
        for route in (plan_list_order(self.store, basket), plan_optimised(self.store, basket, ils_iterations=20)):
            kpis = simulate(self.store, route)
            self.assertAlmostEqual(kpis.distance_covered_m, route.length_m, places=6)
            self.assertEqual(kpis.items_picked, len(basket))
            self.assertTrue(kpis.ready)

    def test_time_is_walking_plus_picking(self):
        basket = random.Random(1).sample(self.catalogue, 5)
        route = plan_list_order(self.store, basket)
        kpis = simulate(self.store, route, walk_speed_mps=2.0, pick_time_s=3.0)
        self.assertAlmostEqual(kpis.time_to_prepare_basket_s, route.length_m / 2.0 + 5 * 3.0, places=6)

    def test_route_starts_at_entrance_and_ends_at_checkout(self):
        basket = random.Random(2).sample(self.catalogue, 4)
        route = plan_optimised(self.store, basket, ils_iterations=10)
        self.assertEqual(route.paths[0][0], self.store.entrance)
        self.assertEqual(route.paths[-1][-1], self.store.checkout)

    def test_optimised_never_worse_than_list_order_on_exact_size(self):
        for seed in range(3):
            basket = random.Random(seed).sample(self.catalogue, 7)
            base = plan_list_order(self.store, basket)
            opt = plan_optimised(self.store, basket, seed=seed)
            self.assertLessEqual(opt.length_m, base.length_m + 1e-6)

    def test_matrix_matches_route_cost(self):
        basket = random.Random(5).sample(self.catalogue, 6)
        d, _ = distance_matrix(self.store, basket)
        route = plan_list_order(self.store, basket)
        self.assertAlmostEqual(path_cost(list(range(len(basket) + 2)), d), route.length_m, places=6)


class MapLoadingTests(unittest.TestCase):
    def test_generated_store_round_trips_through_dict(self):
        data = generate_store(width=40, height=30, n_products=50, seed=2)
        s = StoreMap.from_dict(data)
        self.assertEqual(len(s.products), 50)
        self.assertTrue(s.walkable(s.entrance) and s.walkable(s.checkout))

    def test_ragged_layout_is_rejected(self):
        with self.assertRaises(MapError):
            StoreMap("t", ["E..", "K."], [])

    def test_generator_rejects_too_many_products(self):
        with self.assertRaises(ValueError):
            generate_store(width=20, height=12, n_products=10_000)


if __name__ == "__main__":
    unittest.main()
