import itertools
import unittest

from suprouter.generator import generate_store, random_list
from suprouter.grid import StoreMap, Product, MapError, parse_shopping_list
from suprouter.optimizer import optimize, list_order_plan
from suprouter.simulator import simulate, summary


def tiny():
    rows = ["#########",
            "#S.....C#",
            "#.#####.#",
            "#.......#",
            "#########"]
    prods = [Product("A", "a", 3, 2), Product("B", "b", 5, 2), Product("C", "c", 1, 3),
             Product("D", "d", 7, 3), Product("E", "e", 4, 1)]
    return StoreMap(rows, prods)


class Tests(unittest.TestCase):
    def test_bfs_and_path(self):
        st = tiny()
        s, c = st.starts[0], st.ends[0]
        self.assertEqual(st.bfs(s)[c], 6)
        p = st.path(s, c)
        self.assertEqual((p[0], p[-1], len(p)), (s, c, 7))

    def test_parse_list(self):
        st = tiny()
        self.assertEqual(parse_shopping_list("A:apple\n# c\nB\nA:dup", st), [("A", "apple"), ("B", "")])
        with self.assertRaises(MapError):
            parse_shopping_list("ZZ:nope", st)

    def test_unreachable_product(self):
        rows = ["#####", "#S.C#", "#####"]
        st = StoreMap(rows, [Product("X", "x", 0, 0)])
        with self.assertRaises(MapError):
            st.access_cells("X")

    def test_exact_matches_bruteforce(self):
        st = generate_store("random", 30, 20, 40, seed=3)
        for k in range(5):
            items = random_list(st, 6, k)
            opt = optimize(st, items)
            best = min(list_order_plan(st, [items[i] for i in perm]).distance_cells
                       for perm in itertools.permutations(range(6)))
            self.assertEqual(opt.distance_cells, best)

    def test_heuristic_not_worse_than_list_and_visits_all(self):
        for layout in ("aisles", "islands", "random"):
            st = generate_store(layout, 60, 40, 300, seed=1)
            items = random_list(st, 30, 7)
            opt, base = optimize(st, items, 1.0), list_order_plan(st, items)
            self.assertLessEqual(opt.distance_cells, base.distance_cells)
            self.assertEqual({p.id for p, _ in opt.stops}, {i for i, _ in items})

    def test_simulation_consistent_with_plan(self):
        st = generate_store("aisles", 60, 40, 300, seed=2)
        items = random_list(st, 20, 3)
        plan = optimize(st, items, 1.0)
        tr = simulate(st, plan, walk_speed=1.0, pick_time=5)
        self.assertEqual(tr.total_dist, plan.distance_cells * st.cell_m)
        self.assertEqual(tr.frames[-1].picked, 20)
        self.assertAlmostEqual(tr.total_time, plan.distance_cells + 20 * 5)
        for a, b in zip(tr.path, tr.path[1:]):          # every step is a legal move
            self.assertIn(abs(a - b), (1, st.S))
            self.assertFalse(st.blocked[b])

    def test_multiple_checkouts_and_entrances(self):
        rows = ["#######", "S.....C", "S.###.C", "S.....C", "#######"]
        st = StoreMap(rows, [Product("A", "a", 3, 2)])
        plan = optimize(st, [("A", "a")])
        self.assertLessEqual(plan.distance_cells, 6)

    def test_target_30pct_for_realistic_basket(self):
        wins = 0
        for layout in ("aisles", "islands", "random"):
            st = generate_store(layout, 80, 50, 500, seed=9)
            for k in range(3):
                items = random_list(st, 25, k)
                s = summary(simulate(st, optimize(st, items, 1.0)), simulate(st, list_order_plan(st, items)))
                wins += s["meets_30pct_target"]
        self.assertEqual(wins, 9)


if __name__ == "__main__":
    unittest.main()
