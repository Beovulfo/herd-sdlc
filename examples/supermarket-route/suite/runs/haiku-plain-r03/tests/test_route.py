import itertools
import math
import random
import unittest

from supermarket_route.basket import parse_shopping_list, resolve_basket
from supermarket_route.generator import LAYOUTS, generate_store
from supermarket_route.pathing import WalkDistances
from supermarket_route.planner import plan_list_order, plan_optimized
from supermarket_route.simulator import run_route
from supermarket_route.solver import path_cost, solve_path
from supermarket_route.store import Store

def _grid_store(rows, products=()):
    return Store.from_dict({"name": "t", "cell_size_m": 1.0, "grid": rows, "products": list(products)})


class StoreTests(unittest.TestCase):
    def test_default_access_prefers_walkable_neighbour(self):
        s = _grid_store(["#####", "#E.K#", "#####"], [{"id": "A", "x": 2, "y": 0}])
        # product at (2,0) sits on a wall; its only walkable neighbour is (2,1)
        self.assertEqual(s.products["A"].access, s.cell_at(2, 1))

    def test_product_without_walkable_neighbour_is_rejected(self):
        rows = ["#####", "#E.K#", "#####", "#####"]
        with self.assertRaises(ValueError):
            _grid_store(rows, [{"id": "X", "x": 0, "y": 0}])

    def test_duplicate_product_id_is_rejected(self):
        rows = ["#####", "#E.K#", "#####"]
        with self.assertRaises(ValueError):
            _grid_store(rows, [{"id": "A", "x": 2, "y": 0}, {"id": "A", "x": 1, "y": 0}])

    def test_missing_entrance_or_checkout_is_rejected(self):
        with self.assertRaises(ValueError):
            _grid_store(["#####", "#..K#", "#####"])
        with self.assertRaises(ValueError):
            _grid_store(["#####", "#E..#", "#####"])


class DistanceTests(unittest.TestCase):
    def test_bfs_distance_goes_around_wall(self):
        s = _grid_store(["#####", "#E#.#", "#.#.#", "#...K", "#####"])
        d = WalkDistances(s)
        e = s.cell_at(1, 1)
        k = s.cell_at(4, 3)
        # E(1,1)->(1,2)->(1,3)->(2,3)->(3,3)->(4,3): 5 steps, the direct line is blocked
        self.assertEqual(d.distance(e, k), 5)
        self.assertEqual(d.path(e, k)[0], e)
        self.assertEqual(d.path(e, k)[-1], k)
        self.assertEqual(len(d.path(e, k)) - 1, 5)

    def test_path_is_contiguous(self):
        s = Store.from_dict(generate_store(30, 20, seed=2))
        d = WalkDistances(s)
        p = d.path(s.entrances[0], s.checkouts[0])
        for a, b in zip(p, p[1:]):
            ax, ay = s.xy(a)
            bx, by = s.xy(b)
            self.assertEqual(abs(ax - bx) + abs(ay - by), 1)
            self.assertTrue(s.walkable[b])

    def test_unreachable_reports_inf(self):
        s = _grid_store(["#####", "#E#K#", "#####"])
        d = WalkDistances(s)
        self.assertEqual(d.distance(s.entrances[0], s.checkouts[0]), math.inf)


class SolverTests(unittest.TestCase):
    def test_matches_brute_force_on_small_instances(self):
        for seed in range(15):
            rng = random.Random(seed)
            pts = [(rng.random() * 100, rng.random() * 100) for _ in range(7)]  # start, 5 picks, end
            D = [[math.dist(a, b) for b in pts] for a in pts]
            start, end = 0, 6
            picks = [1, 2, 3, 4, 5]
            best = min(path_cost(D, [start, *perm, end]) for perm in itertools.permutations(picks))
            _, cost = solve_path(D, start, picks, end, iterations=200, seed=seed)
            self.assertAlmostEqual(cost, best, places=6, msg=f"seed {seed}")

    def test_endpoints_fixed_and_all_picks_visited(self):
        rng = random.Random(5)
        pts = [(rng.random(), rng.random()) for _ in range(30)]
        D = [[math.dist(a, b) for b in pts] for a in pts]
        path, cost = solve_path(D, 0, list(range(1, 29)), 29, iterations=50)
        self.assertEqual(path[0], 0)
        self.assertEqual(path[-1], 29)
        self.assertEqual(sorted(path[1:-1]), list(range(1, 29)))
        self.assertAlmostEqual(cost, path_cost(D, path))


class BasketTests(unittest.TestCase):
    def test_parse_and_resolve(self):
        text = "# list\nP1: Milk\n\nP2:Bread\nP1:Milk again\nZZ: unknown\n"
        entries = parse_shopping_list(text)
        s = _grid_store(["#####", "#E.K#", "#####"],
                        [{"id": "P1", "x": 2, "y": 0}, {"id": "P2", "x": 1, "y": 2}])
        items, unknown = resolve_basket(s, entries)
        self.assertEqual([p.pid for p in items], ["P1", "P2"])
        self.assertEqual(unknown, ["ZZ"])


class PlannerSimulatorTests(unittest.TestCase):
    def _setup(self, seed, layout="aisles", size=12):
        data = generate_store(40, 30, layout=layout, seed=seed)
        store = Store.from_dict(data)
        rng = random.Random(seed)
        items = rng.sample(list(store.products.values()), size)
        return store, WalkDistances(store), items

    def test_optimized_never_worse_than_list_order(self):
        for layout in LAYOUTS:
            store, dist, items = self._setup(3, layout)
            base = plan_list_order(store, dist, items)
            opt = plan_optimized(store, dist, items, iterations=100)
            self.assertLessEqual(opt.distance_cells, base.distance_cells + 1e-9, msg=layout)

    def test_simulation_matches_planned_distance_and_time(self):
        store, dist, items = self._setup(4, "L")
        plan = plan_optimized(store, dist, items, iterations=100)
        res = run_route(store, dist, plan, walk_speed_mps=1.2, pick_time_s=4.0)
        self.assertAlmostEqual(res.distance_m, plan.distance_cells * store.cell_size_m, places=6)
        self.assertAlmostEqual(res.walk_time_s, res.distance_m / 1.2, places=6)
        self.assertAlmostEqual(res.time_to_prepare_s, res.walk_time_s + len(items) * 4.0, places=6)
        self.assertEqual(len(res.picks), len(items))
        self.assertEqual(res.trail[0], store.entrances[0])
        self.assertIn(res.trail[-1], store.checkouts)

    def test_step_callback_reports_running_kpis(self):
        store, dist, items = self._setup(5, "islands", size=6)
        plan = plan_list_order(store, dist, items)
        snaps = []
        res = run_route(store, dist, plan, on_step=snaps.append)
        self.assertEqual(snaps[-1].event, "done")
        self.assertAlmostEqual(snaps[-1].distance_m, res.distance_m)
        times = [s.t_s for s in snaps]
        self.assertEqual(times, sorted(times))
        self.assertEqual(snaps[-1].picked, len(items))

    def test_list_order_baseline_follows_list(self):
        store, dist, items = self._setup(6, "aisles", size=5)
        plan = plan_list_order(store, dist, items)
        self.assertEqual([s.label for s in plan.stops[1:-1]], [p.pid for p in items])


class GeneratorTests(unittest.TestCase):
    def test_layouts_are_valid_and_deterministic(self):
        for layout in LAYOUTS:
            a = generate_store(40, 30, layout=layout, seed=11)
            b = generate_store(40, 30, layout=layout, seed=11)
            self.assertEqual(a, b)
            s = Store.from_dict(a)
            self.assertGreater(len(s.products), 50, msg=layout)
            d = WalkDistances(s)
            f = d.field(s.entrances[0])
            for p in s.products.values():
                self.assertGreaterEqual(f[p.access], 0, msg=f"{layout} {p.pid} unreachable")


if __name__ == "__main__":
    unittest.main()
