import itertools
import unittest

from routeopt import (Params, RoutingContext, Store, Product, StoreError, compare,
                      parse_shopping_list, plan_route, timeline)
from routeopt.layouts import generate_store, random_list
from routeopt import tsp
from routeopt.sim import simulate

TINY = Store("tiny", ["#######",
                      "#S...E#",
                      "#.###.#",
                      "#.....#",
                      "#######"],
             [Product("A", "alpha", 2, 2), Product("B", "beta", 4, 2)], 1.0)


class Tests(unittest.TestCase):
    def test_path_is_walkable_and_continuous(self):
        ctx = RoutingContext(TINY, list(TINY.products.values()))
        plan = plan_route(ctx, "optimized")
        self.assertEqual(plan.path[0], TINY.start)
        self.assertEqual(plan.path[-1], TINY.end)
        for (x0, y0), (x1, y1) in zip(plan.path, plan.path[1:]):
            self.assertTrue(TINY.is_free(x1, y1))
            self.assertLessEqual(max(abs(x1 - x0), abs(y1 - y0)), 1)
        self.assertEqual(len(plan.pick_at), 2)

    def test_held_karp_matches_brute_force(self):
        import random
        rng = random.Random(1)
        for n in (1, 2, 5, 7):
            pts = [(rng.random(), rng.random()) for _ in range(n + 2)]
            D = [[((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** .5 for b in pts] for a in pts]
            best = min(tsp.tour_cost(D, [0, *p, n + 1]) for p in itertools.permutations(range(1, n + 1)))
            self.assertAlmostEqual(tsp.tour_cost(D, tsp.held_karp(D, n)), best)

    def test_heuristic_close_to_exact(self):
        import random
        rng = random.Random(2)
        n = 11
        pts = [(rng.random(), rng.random()) for _ in range(n + 2)]
        D = [[((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** .5 for b in pts] for a in pts]
        exact = tsp.tour_cost(D, tsp.held_karp(D, n))
        t = tsp._local(D, tsp._insertion(D, n))
        self.assertLessEqual(tsp.tour_cost(D, t), exact * 1.10)

    def test_optimized_never_worse_and_visits_all(self):
        for layout in ("aisles", "racetrack", "irregular"):
            s = generate_store(layout, 90, 60, 80, seed=3)
            L = random_list(s, 15, seed=4)
            ctx = RoutingContext(s, L)
            o, b = plan_route(ctx, "optimized", 0.3), plan_route(ctx, "list")
            self.assertLessEqual(o.length_cells, b.length_cells + 1e-9)
            self.assertEqual(sorted(o.order), sorted(p.id for p in L))
            self.assertEqual(b.order, [p.id for p in L])

    def test_simulation_kpis_consistent(self):
        s = generate_store("aisles", 90, 60, 80, seed=5)
        ctx = RoutingContext(s, random_list(s, 8, seed=1))
        plan = plan_route(ctx, "optimized")
        P = Params(speed_mps=2.0, pick_s=10.0)
        ev = list(simulate(s, plan, P))
        last = ev[-1]
        self.assertEqual(last.kind, "done")
        self.assertEqual(last.picked, 8)
        self.assertAlmostEqual(last.t, last.dist_m / 2.0 + 80.0, places=6)
        self.assertAlmostEqual(last.dist_m, plan.length_cells * s.cell_m, places=6)
        self.assertTrue(all(a.t <= b.t and a.dist_m <= b.dist_m for a, b in zip(ev, ev[1:])))

    def test_target_30_percent_on_every_layout(self):
        for layout in ("aisles", "racetrack", "irregular"):
            s = generate_store(layout, 160, 100, 400, seed=7)
            ctx = RoutingContext(s, random_list(s, 25, seed=9))
            c = compare(timeline(s, plan_route(ctx, "list")), timeline(s, plan_route(ctx, "optimized", 0.5)))
            self.assertGreater(c.time_saving, 0.30, layout)

    def test_parse_list(self):
        prods, warns = parse_shopping_list("A:alpha\n# c\n\nB\nA:alpha\nB: wrong\n", TINY)
        self.assertEqual([p.id for p in prods], ["A", "B"])
        self.assertEqual(len(warns), 3)  # dup A, name mismatch B, dup B
        with self.assertRaises(StoreError):
            parse_shopping_list("Z:nope", TINY)

    def test_bad_maps(self):
        with self.assertRaises(StoreError):
            Store("x", ["#.#", "..."], [])                       # no start
        with self.assertRaises(StoreError):
            Store("x", ["S.", "#"], [])                          # ragged
        walled = Store("w", ["S#.", "###", "..E"], [Product("A", "a", 2, 0)])
        with self.assertRaises(StoreError):
            RoutingContext(walled, [walled.products["A"]])       # unreachable

    def test_empty_and_single_item(self):
        ctx = RoutingContext(TINY, [])
        self.assertEqual(plan_route(ctx, "optimized").order, [])
        ctx = RoutingContext(TINY, [TINY.products["B"]])
        self.assertEqual(plan_route(ctx, "optimized").order, ["B"])


if __name__ == "__main__":
    unittest.main()
