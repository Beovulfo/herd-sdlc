import itertools
import unittest

from routeopt.generator import generate_store, sample_list
from routeopt.model import Grid, Store, parse_shopping_list
from routeopt.optimizer import Problem, plan, realize, solve_order
from routeopt.simulate import Config, Timeline

MAP = {
    "layout": ["#########",
               "#S.....E#",
               "#.#####.#",
               "#.#...#.#",
               "#.#.#.#.#",
               "#.......#",
               "#########"],
    "products": [{"id": "A", "name": "Alpha", "x": 3, "y": 3},
                 {"id": "B", "name": "Bravo", "x": 5, "y": 3},
                 {"id": "C", "name": "Charlie", "x": 4, "y": 4},
                 {"id": "D", "name": "Delta", "x": 1, "y": 2}],
}


class Tests(unittest.TestCase):
    def test_route_valid_and_picks_everything(self):
        for layout in ("aisles", "islands"):
            s = generate_store(60, 40, 200, layout, seed=3)
            g = Grid(s)
            ids = sample_list(s, 20, 1)
            opt, base = plan(s, g, ids, time_limit=0.5)
            for r in (opt, base):
                self.assertEqual(sorted(r.order), sorted(ids))
                self.assertEqual(r.cells[0], g.idx(*s.start))
                self.assertEqual(r.cells[-1], g.idx(*s.end))
                for a, b in zip(r.cells, r.cells[1:]):   # unit steps through floor only
                    self.assertIn(b - a, (1, -1, g.w2, -g.w2))
                    self.assertTrue(g.walk[b])
                picked = [p for ps in r.pick_at.values() for p in ps]
                self.assertEqual(sorted(picked), sorted(ids))
            self.assertLessEqual(opt.steps, base.steps)

    def test_exact_matches_bruteforce(self):
        s = Store.from_dict(MAP)
        g = Grid(s)
        prob = Problem(s, g, ["A", "B", "C", "D"])
        best = min(realize(prob, list(p)).steps for p in itertools.permutations(range(4)))
        self.assertEqual(realize(prob, solve_order(prob)).steps, best)

    def test_heuristic_close_to_exact(self):
        s = generate_store(60, 40, 200, "aisles", seed=5)
        g = Grid(s)
        prob = Problem(s, g, sample_list(s, 11, 2))
        exact = realize(prob, solve_order(prob, exact_max=12)).steps
        heur = realize(prob, solve_order(prob, time_limit=1, exact_max=0)).steps
        self.assertLessEqual(heur, exact * 1.05)

    def test_timeline_kpis(self):
        s = Store.from_dict(MAP)
        g = Grid(s)
        opt, base = plan(s, g, ["A", "B", "C", "D"])
        cfg = Config(1.0, 10.0, 1.0)
        tl = Timeline(opt, g, s, cfg)
        self.assertAlmostEqual(tl.finish_time, opt.steps * 1.0 + 40.0)
        self.assertEqual(tl.distance, opt.steps)
        self.assertEqual(tl.state_at(0)["picked"], 0)
        self.assertEqual(tl.state_at(1e9)["picked"], 4)

    def test_parse_list(self):
        s = Store.from_dict(MAP)
        self.assertEqual(parse_shopping_list("A:Alpha\n\n# c\nD: delta\nA:Alpha", s), ["A", "D"])
        with self.assertRaises(ValueError):
            parse_shopping_list("Z:nope", s)

    def test_unreachable_product_reported(self):
        d = dict(MAP, layout=["#######", "#S...E#", "#######", "#.....#", "#######"],
                 products=[{"id": "X", "name": "Hidden", "x": 3, "y": 3}])
        s = Store.from_dict(d)
        with self.assertRaises(ValueError):
            Problem(s, Grid(s), ["X"])

    def test_empty_and_multi_location(self):
        s = Store.from_dict(dict(MAP, products=[{"id": "M", "name": "Multi", "locations": [[3, 3], [1, 2]]}]))
        opt, base = plan(s, Grid(s), ["M"])
        self.assertEqual(opt.order, ["M"])


if __name__ == "__main__":
    unittest.main()
