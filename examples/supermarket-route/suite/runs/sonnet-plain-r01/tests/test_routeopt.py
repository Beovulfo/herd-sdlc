import itertools
import random
import unittest

from routeopt.generate import generate_store, random_list
from routeopt.cli import _store_from_dict
from routeopt.optimizer import build_route, plan_order, solve_open_tsp, distance_matrix
from routeopt.simulate import SimConfig, Timeline, compare
from routeopt.store import MapError, Product, StoreMap, parse_shopping_list

GRID = ["#########",
        "#.......#",
        "#.SSSSS.#",
        "#.......#",
        "#E.....K#",
        "#########"]


def tiny():
    return StoreMap(GRID, [Product("A", "Apple", 2, 2), Product("B", "Bread", 6, 2)])


class Tests(unittest.TestCase):
    def test_route_is_contiguous_and_picks_in_order(self):
        s = tiny()
        r = build_route(s, ["B", "A"])
        for a, b in zip(r.path, r.path[1:]):
            self.assertIn(b - a, s.offsets)
        self.assertEqual([p for _, p in r.picks], ["B", "A"])
        self.assertEqual(r.path[0], s.start)
        self.assertEqual(r.path[-1], s.end)

    def test_timeline_kpis(self):
        s = tiny()
        r = build_route(s, ["A", "B"])
        tl = Timeline(s, r, SimConfig(1.0, 5.0))
        self.assertEqual(tl.total_time, r.steps * 1.0 + 10.0)
        self.assertEqual(tl.total_distance, r.steps)
        self.assertEqual(tl.state_at(tl.total_time)["picked"], 2)
        self.assertEqual(tl.state_at(0)["picked"], 0)

    def test_tsp_matches_brute_force(self):
        rng = random.Random(3)
        for n in (5, 7):
            pts = [(rng.randint(0, 30), rng.randint(0, 30)) for _ in range(n + 2)]
            D = [[abs(a[0] - b[0]) + abs(a[1] - b[1]) for b in pts] for a in pts]
            best = min(sum(D[x][y] for x, y in zip((n,) + p, p + (n + 1,))) for p in itertools.permutations(range(n)))
            o = solve_open_tsp(D, n, n, n + 1)
            self.assertEqual(sum(D[x][y] for x, y in zip([n] + o, o + [n + 1])), best)

    def test_heuristic_close_to_exact_at_boundary(self):
        # n=12 exact vs. local search forced on the same instance (n=13 w/ dummy at E)
        rng = random.Random(5)
        pts = [(rng.randint(0, 50), rng.randint(0, 50)) for _ in range(14)]
        D = [[abs(a[0] - b[0]) + abs(a[1] - b[1]) for b in pts] for a in pts]
        cost = lambda o: sum(D[x][y] for x, y in zip([12] + o, o + [13]))
        exact = cost(solve_open_tsp(D, 12, 12, 13))
        # heuristic path: pretend n=13 by duplicating a node at the start
        D2 = [r[:12] + [r[0]] + r[12:] for r in D]
        D2 = D2[:12] + [D2[0]] + D2[12:]
        h = solve_open_tsp(D2, 13, 13, 14, iters=300)
        hc = sum(D2[x][y] for x, y in zip([13] + h, h + [14]))
        self.assertLessEqual(hc, exact * 1.05)

    def test_input_validation(self):
        s = tiny()
        with self.assertRaises(MapError):
            parse_shopping_list("Z:ghost", s)
        ids, warns = parse_shopping_list("A:Apple\n# c\nA:Apple\nB:wrong name\n", s)
        self.assertEqual(ids, ["A", "B"])
        self.assertEqual(len(warns), 2)

    def test_unreachable_product(self):
        g = ["#######", "#E...K#", "#.###.#", "#.#S#.#", "#.###.#", "#######"]
        s = StoreMap(g, [Product("X", "Walled", 3, 3)])
        with self.assertRaises(MapError):
            s.access_cells("X")

    def test_savings_over_30pct_on_varied_stores(self):
        for layout, w, h, l in [("aisles", 50, 30, False), ("islands", 60, 40, False), ("aisles", 80, 50, True)]:
            d = generate_store(layout, w, h, seed=2, lshape=l)
            s = _store_from_dict(d)
            for i in range(3):
                pids = [p["id"] for p in random.Random(i).sample(d["products"], 20)]
                opt = build_route(s, plan_order(s, pids, iters=50, time_limit=2))
                _, _, r = compare(s, build_route(s, pids), opt, SimConfig())
                self.assertGreater(r["time_saving_pct"], 30, (layout, i, r))


if __name__ == "__main__":
    unittest.main()
