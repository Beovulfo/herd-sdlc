import itertools
import random
import unittest

from route_optimizer.generator import generate_store, random_basket
from route_optimizer.planner import (
    Planner,
    _held_karp,
    _heuristic,
    bfs_distances,
    optimize,
    path_cost,
)
from route_optimizer.simulator import compare, simulate
from route_optimizer.store import Product, Store, parse_basket

# Tiny store: one shelf block with three products, entrance bottom-left, checkout top-left.
SMALL_GRID = [
    "X........",
    ".........",
    "..#####..",
    ".........",
    "E........",
]


def small_store():
    products = [
        Product("A", "Apple", 3, 2),
        Product("B", "Bread", 6, 2),
        Product("C", "Cheese", 2, 2),
    ]
    return Store("t", 1.0, SMALL_GRID, products)


class DistanceTests(unittest.TestCase):
    def test_bfs_open_grid_is_manhattan(self):
        store = Store("open", 1.0, [".E..", "....", "...X"], [])
        dist = bfs_distances(store, [store.entrance])
        self.assertEqual(dist[store.index(3, 2)], abs(3 - 1) + abs(2 - 0))

    def test_bfs_routes_around_obstacles(self):
        grid = ["E#.", "..X", "..."]
        store = Store("wall", 1.0, grid, [])
        dist = bfs_distances(store, [store.entrance])
        self.assertEqual(dist[store.checkout], 3)  # down, right, up: around the wall

    def test_unreachable_checkout_is_rejected(self):
        grid = ["E#X", "##.", "###"]
        store = Store("cut", 1.0, grid, [Product("Z", "Z", 0, 1)])
        with self.assertRaises(ValueError):
            Planner(store, [store.products["Z"]])


class SolverTests(unittest.TestCase):
    @staticmethod
    def random_matrix(n, rng):
        # random symmetric metric-free matrix: solver must still be optimal for held-karp
        size = n + 2
        m = [[0] * size for _ in range(size)]
        for i in range(size):
            for j in range(i + 1, size):
                m[i][j] = m[j][i] = rng.randint(1, 50)
        return m

    def test_held_karp_matches_brute_force(self):
        rng = random.Random(3)
        for n in range(2, 7):
            m = self.random_matrix(n, rng)
            best = min(
                path_cost(m, [0, *perm, n + 1])
                for perm in itertools.permutations(range(1, n + 1))
            )
            order = _held_karp(m, n)
            self.assertEqual(sorted(order), list(range(1, n + 1)))
            self.assertEqual(path_cost(m, [0, *order, n + 1]), best)

    def test_optimize_never_worse_than_list_order(self):
        rng = random.Random(5)
        for n in (3, 8, 15, 30):
            m = self.random_matrix(n, rng)
            order = optimize(m)
            self.assertEqual(sorted(order), list(range(1, n + 1)))
            self.assertLessEqual(
                path_cost(m, [0, *order, n + 1]),
                path_cost(m, [0, *range(1, n + 1), n + 1]),
            )

    def test_heuristic_is_valid_and_improves_on_nearest_neighbour(self):
        rng = random.Random(11)
        n = 25
        m = self.random_matrix(n, rng)
        nearest = [0]
        remaining = set(range(1, n + 1))
        while remaining:
            nxt = min(remaining, key=lambda k: m[nearest[-1]][k])
            nearest.append(nxt)
            remaining.remove(nxt)
        nearest.append(n + 1)
        order = _heuristic(m, n)
        self.assertEqual(sorted(order), list(range(1, n + 1)))
        self.assertLessEqual(path_cost(m, [0, *order, n + 1]), path_cost(m, nearest))


class SimulationTests(unittest.TestCase):
    def test_simulated_distance_and_time_are_consistent(self):
        store = small_store()
        items = [store.products["B"], store.products["A"], store.products["C"]]
        cells = Planner(store, items).assign([0, 1, 2])[0]
        res = simulate(store, items, cells, "t", walk_speed_mps=1.0, pick_time_s=5.0)
        # each step is one cell of 1.0 m at 1.0 m/s
        self.assertEqual(res.steps, len(res.trace) - 1)
        self.assertAlmostEqual(res.distance_m, res.steps * 1.0)
        self.assertAlmostEqual(res.time_to_prepare_s, res.distance_m + 3 * 5.0)
        # consecutive trace cells are adjacent walkable cells
        for a, b in zip(res.trace, res.trace[1:]):
            ax, ay = store.xy(a)
            bx, by = store.xy(b)
            self.assertEqual(abs(ax - bx) + abs(ay - by), 1)
            self.assertTrue(store.walkable[b])

    def test_every_item_is_picked_from_an_access_cell(self):
        store = small_store()
        items = [store.products["C"], store.products["B"]]
        cells, _ = Planner(store, items).assign([0, 1])
        res = simulate(store, items, cells)
        for (pid, _t), cell in zip(res.picks, cells):
            self.assertIn(cell, store.access_cells(pid))
            self.assertIn(cell, res.trace)
        self.assertEqual([pid for pid, _ in res.picks], ["C", "B"])
        self.assertEqual(res.trace[-1], store.checkout)

    def test_planned_cost_equals_simulated_distance(self):
        store = small_store()
        items = [store.products[k] for k in ("A", "B", "C")]
        planner = Planner(store, items)
        for order in ([0, 1, 2], [2, 0, 1], [1, 2, 0]):
            cells, planned = planner.assign(order)
            res = simulate(store, [items[k] for k in order], cells)
            self.assertAlmostEqual(res.distance_m, planned * store.cell_size_m)

    def test_multi_access_product_uses_a_single_consistent_pick_cell(self):
        # product on a shelf that can be reached from both sides
        grid = ["E.....X", "..###..", "......."]
        store = Store("two-sided", 1.0, grid, [Product("S", "Shelf", 3, 1)])
        items = [store.products["S"]]
        cells, cost = Planner(store, items).assign([0])
        self.assertEqual(len(cells), 1)
        res = simulate(store, items, cells)
        self.assertAlmostEqual(res.distance_m, cost)

    def test_optimized_time_not_worse_than_list_order_on_random_store(self):
        data = generate_store(40, 30, seed=2)
        store = Store.from_dict(data)
        rng = random.Random(9)
        for _ in range(3):
            items = random_basket(store, 12, rng)
            res = compare(store, items)
            self.assertLessEqual(res["optimized"].time_to_prepare_s,
                                 res["baseline"].time_to_prepare_s + 1e-9)

    def test_parse_basket_respects_list_order(self):
        store = small_store()
        items = parse_basket(store, ["# list", "C:Cheese", "", "A:Apple"])
        self.assertEqual([p.id for p in items], ["C", "A"])
        with self.assertRaises(ValueError):
            parse_basket(store, ["Z:Unknown"])


class GeneratorTests(unittest.TestCase):
    def test_generated_store_is_connected_and_has_products(self):
        for seed in (1, 2, 3):
            data = generate_store(60, 40, seed=seed)
            store = Store.from_dict(data)
            self.assertGreater(len(store.products), 100)
            dist = bfs_distances(store, [store.entrance])
            self.assertGreaterEqual(dist[store.checkout], 0)
            for pid in store.products:
                self.assertTrue(any(dist[c] >= 0 for c in store.access_cells(pid)))


if __name__ == "__main__":
    unittest.main()
