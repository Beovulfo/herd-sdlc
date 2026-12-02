"""C1 scale: a 300x300 store (90000 cells) with 40 items under 30 s."""
import time
import unittest

from routeopt.gen import make_map, random_list
from routeopt.sim import simulate


class ScaleTests(unittest.TestCase):
    def test_300x300_40_items_under_30s(self):
        m, items = make_map("aisles", 300, 300, seed=4, n_products=40)
        lst = random_list(items, 40, seed=4)
        t0 = time.perf_counter()
        _, summ = simulate(m, lst)
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 30.0, f"took {elapsed:.1f}s")
        self.assertTrue(summ[0].startswith("optimized: time="), summ)

    def test_hall_300x300_40_items_under_30s(self):
        m, items = make_map("hall", 300, 300, seed=5, n_products=40)
        lst = random_list(items, 40, seed=5)
        t0 = time.perf_counter()
        _, summ = simulate(m, lst)
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 30.0, f"took {elapsed:.1f}s")


if __name__ == "__main__":
    unittest.main()
