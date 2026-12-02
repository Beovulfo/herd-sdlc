import itertools
import json
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from route_optimizer import (  # noqa: E402
    SimParams,
    compare_routes,
    distance_matrix,
    held_karp,
    heuristic_route,
    load_store,
    parse_shopping_list,
    store_from_dict,
)
from route_optimizer.generate import generate_store  # noqa: E402
from route_optimizer.pipeline import build_stops  # noqa: E402
from route_optimizer.routing import route_cost, shortest_path  # noqa: E402
from route_optimizer.simulator import iter_simulation, run_simulation  # noqa: E402

# A small store with a wall the aisle must go around, and a shelf row.
SMALL = {
    "name": "small",
    "cell_size_m": 1.0,
    "grid": [
        "##########",
        "#S.......#",
        "#.#####..#",
        "#.#...#..#",
        "#.#.#.#..#",
        "#...#.#P.#",
        "##########",
    ],
    "products": [
        {"id": "A", "short_name": "APPLE", "x": 4, "y": 2},
        {"id": "B", "short_name": "BREAD", "x": 4, "y": 4},
        {"id": "C", "short_name": "CHEESE", "x": 8, "y": 3},
    ],
}


class StoreTests(unittest.TestCase):
    def test_markers_and_products_load(self):
        s = store_from_dict(SMALL)
        self.assertEqual(s.entrance, (1, 1))
        self.assertEqual(s.packing_point, (7, 5))
        self.assertEqual(s.products["A"].short_name, "APPLE")

    def test_product_is_picked_from_a_walkable_neighbour(self):
        s = store_from_dict(SMALL)
        cell = s.pick_cell("A")
        self.assertTrue(s.is_walkable(cell))
        sx, sy = s.products["A"].shelf_cell
        self.assertEqual(abs(cell[0] - sx) + abs(cell[1] - sy), 1)

    def test_rejects_ragged_grid(self):
        bad = dict(SMALL, grid=["###", "#.##"])
        with self.assertRaises(ValueError):
            store_from_dict(bad)

    def test_rejects_shelf_without_walkable_side(self):
        bad = dict(SMALL, products=[{"id": "X", "short_name": "x", "x": 0, "y": 0}])
        with self.assertRaises(ValueError):
            store_from_dict(bad)

    def test_shopping_list_parsing(self):
        items = parse_shopping_list("# list\nA:APPLE 1KG, B\nC:CHEESE\nA:duplicate\n")
        self.assertEqual(items, [("A", "APPLE 1KG"), ("B", None), ("C", "CHEESE")])


class RoutingTests(unittest.TestCase):
    def test_astar_goes_around_a_wall(self):
        s = store_from_dict(SMALL)
        dist, path = shortest_path(s, (1, 1), (7, 4)) or (None, None)
        self.assertIsNotNone(path)
        self.assertEqual(path[0], (1, 1))
        self.assertEqual(path[-1], (7, 4))
        # straight-line distance is not achievable because of the wall
        self.assertGreater(dist, math.hypot(6, 3))
        for a, b in zip(path, path[1:]):
            self.assertTrue(s.is_walkable(b))

    def test_no_corner_cutting_between_obstacles(self):
        # (1,1) -> (2,2) looks like a diagonal step, but (2,1) is a wall, so
        # the diagonal is forbidden and the walker must go around via (1,2).
        grid = ["#####", "#.#.#", "#..##", "#####"]
        s = store_from_dict(
            {"grid": grid, "entrance": [1, 1], "packing_point": [2, 2], "cell_size_m": 1.0}
        )
        dist, path = shortest_path(s, (1, 1), (2, 2))
        self.assertEqual(path, [(1, 1), (1, 2), (2, 2)])
        self.assertAlmostEqual(dist, 2.0)

    def test_held_karp_matches_brute_force(self):
        rng = random.Random(3)
        for n in range(1, 7):
            pts = [(rng.random() * 100, rng.random() * 100) for _ in range(n + 2)]
            mat = [[math.dist(a, b) for b in pts] for a in pts]
            best = min(
                route_cost(mat, [0, *perm, n + 1])
                for perm in itertools.permutations(range(1, n + 1))
            )
            seq = held_karp(mat)
            self.assertAlmostEqual(route_cost(mat, seq), best, places=9)
            self.assertEqual(sorted(seq[1:-1]), list(range(1, n + 1)))

    def test_heuristic_is_close_to_optimal_on_medium_instances(self):
        rng = random.Random(11)
        worst = 1.0
        for _ in range(20):
            n = 10
            pts = [(rng.random() * 200, rng.random() * 200) for _ in range(n + 2)]
            mat = [[math.dist(a, b) for b in pts] for a in pts]
            opt = route_cost(mat, held_karp(mat))
            heur = route_cost(mat, heuristic_route(mat, restarts=8, seed=0))
            worst = max(worst, heur / opt)
        self.assertLess(worst, 1.05)


class SimulationTests(unittest.TestCase):
    def test_simulated_distance_matches_planned_matrix(self):
        s = store_from_dict(SMALL)
        ids = ["C", "A", "B"]
        stops = build_stops(s, ids)
        mat = distance_matrix(s, [x.cell for x in stops])
        run = run_simulation(s, stops, SimParams(walk_speed_mps=1.0, pick_time_s=5.0), "t")
        self.assertAlmostEqual(run.distance_m, route_cost(mat, list(range(len(stops)))), places=6)

    def test_time_is_walking_plus_picking(self):
        s = store_from_dict(SMALL)
        params = SimParams(walk_speed_mps=2.0, pick_time_s=4.0, packing_time_s=1.0)
        stops = build_stops(s, ["A", "B"])
        run = run_simulation(s, stops, params, "t")
        self.assertAlmostEqual(run.time_to_prepare_s, run.distance_m / 2.0 + 2 * 4.0 + 1.0, places=6)
        self.assertEqual(run.sequence, ["A", "B"])

    def test_step_by_step_snapshots_are_monotonic(self):
        s = store_from_dict(SMALL)
        stops = build_stops(s, ["A", "C"])
        snaps = list(iter_simulation(s, stops, SimParams()))
        times = [x.t_s for x in snaps]
        dists = [x.distance_m for x in snaps]
        self.assertEqual(times, sorted(times))
        self.assertEqual(dists, sorted(dists))
        self.assertEqual(snaps[-1].event, "basket_ready")
        self.assertEqual(snaps[-1].picked, 2)


class OptimizationTests(unittest.TestCase):
    def test_optimized_never_worse_than_list_order(self):
        data = generate_store(width_m=40, height_m=30, seed=4)
        s = store_from_dict(data)
        rng = random.Random(0)
        ids = rng.sample(list(s.products), 15)
        cmp = compare_routes(s, ids, restarts=4)
        self.assertLessEqual(cmp.optimized.distance_m, cmp.baseline.distance_m + 1e-6)
        self.assertLessEqual(cmp.optimized.time_to_prepare_s, cmp.baseline.time_to_prepare_s + 1e-6)
        self.assertEqual(sorted(cmp.optimized.sequence), sorted(ids))
        self.assertEqual(cmp.baseline.sequence, ids)

    def test_generated_store_round_trips_through_file(self):
        data = generate_store(width_m=30, height_m=20, seed=2)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "store.json"
            p.write_text(json.dumps(data))
            s = load_store(p)
        self.assertGreater(len(s.products), 0)


if __name__ == "__main__":
    unittest.main()
