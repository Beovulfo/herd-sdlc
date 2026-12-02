import random
import unittest

from routeopt.gen import make_grid
from routeopt.mapio import InputError, Product, Store
from routeopt.planner import Planner
from routeopt.sim import compare
from tests.helpers import face_of, flood, start_of


class RefusalTests(unittest.TestCase):
    """The planner refuses exactly when a plain flood fill says a requested product cannot be reached."""

    def test_refuse_iff_flood_fill_says_unreachable(self):
        for seed in range(60):
            rng = random.Random(seed)
            rows, cols = 12, 16
            grid = make_grid("random", rows, cols, rng)
            start = start_of(grid)
            reach = flood(grid, start)
            products = []
            for i in range(4):
                r, c = rng.randrange(rows), rng.randrange(cols)
                if (r, c) == start:
                    continue
                products.append(Product(f"P{i}", f"item {i}", r, c))
            if not products:
                continue
            expect_refusal = any(face_of(grid, (p.row, p.col), reach) is None for p in products)
            store = Store(rows, cols, grid, start, {p.pid: p for p in products})
            try:
                compare(store, products)
                refused = False
            except InputError:
                refused = True
            self.assertEqual(refused, expect_refusal, seed)


if __name__ == "__main__":
    unittest.main()
