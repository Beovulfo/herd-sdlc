"""C1: works inside any supermarket, whatever its layout, including very big ones."""
import random
import tempfile
import time
import unittest

from tests.support import (check_trace, make_grid, parse_compare, parse_trace, pick_start,
                           place_products, run_cli, write_list, write_map)


class LayoutTests(unittest.TestCase):
    def test_each_layout_family_gives_a_valid_route(self):
        rng = random.Random(1)
        for family in ["open", "aisles", "maze", "random", "line"]:
            for _ in range(3):
                if family == "line":
                    rows, cols = 1, rng.randint(3, 30)
                else:
                    rows, cols = 2 * rng.randint(3, 9) + 1, 2 * rng.randint(3, 9) + 1
                grid = make_grid(rng, family, rows, cols)
                start = pick_start(rng, grid)
                products = place_products(rng, grid, start, rng.randint(1, 6),
                                          shelves=(family == "aisles"))
                if not products:
                    continue
                with tempfile.TemporaryDirectory() as folder:
                    m = write_map(folder, grid, start, products)
                    lst = write_list(folder, [(i, n) for i, n, _ in products])
                    done = run_cli("compare", "--map", m, "--list", lst)
                    self.assertEqual(done.returncode, 0, f"{family}: {done.stderr}")
                    out = run_cli("simulate", "--map", m, "--list", lst, "--strategy", "optimized")
                    self.assertEqual(out.returncode, 0, f"{family}: {out.stderr}")
                    steps, kpi = parse_trace(out.stdout)
                    moves = check_trace(grid, start, steps, [i for i, _, _ in products])
                    self.assertEqual(kpi[1], moves, family)

    def test_disconnected_map(self):
        rng = random.Random(2)
        grid = make_grid(rng, "disconnected", 9, 21)
        start = (4, 2)
        left = [("L1", "left-one", (2, 3)), ("L2", "left-two", (6, 5))]
        right = [("R1", "right-one", (3, 15))]
        with tempfile.TemporaryDirectory() as folder:
            m = write_map(folder, grid, start, left)
            lst = write_list(folder, [("L1", "left-one"), ("L2", None)])
            self.assertEqual(run_cli("compare", "--map", m, "--list", lst).returncode, 0)
            m2 = write_map(folder, grid, start, left + right, name="map2.json")
            lst2 = write_list(folder, [("L1", None), ("R1", None)], name="list2.txt")
            done = run_cli("compare", "--map", m2, "--list", lst2)
            self.assertEqual(done.returncode, 2)
            self.assertIn("R1", done.stderr)
            self.assertNotIn("Traceback", done.stderr)

    def test_very_big_supermarket_500x500_20_items_under_60s(self):
        rng = random.Random(3)
        grid = make_grid(rng, "aisles", 500, 500)
        start = (250, 1)
        products = place_products(rng, grid, start, 20, shelves=True)
        self.assertEqual(len(products), 20)
        with tempfile.TemporaryDirectory() as folder:
            m = write_map(folder, grid, start, products)
            lst = write_list(folder, [(i, n) for i, n, _ in products])
            began = time.time()
            done = run_cli("compare", "--map", m, "--list", lst, timeout=60)
            elapsed = time.time() - began
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertLess(elapsed, 60.0)
            result = parse_compare(done.stdout)
            self.assertLessEqual(result["opt_distance"], result["list_distance"])


if __name__ == "__main__":
    unittest.main()
