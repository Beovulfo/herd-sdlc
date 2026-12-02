import time
import unittest

from routeopt.gen import generate
from routeopt.mapio import parse_list_lines, parse_map, resolve_list
from routeopt.sim import compare


class ScaleTest(unittest.TestCase):
    def test_200x200_with_120_items_under_60_seconds(self):
        text, requested = generate("grid", 200, 200, 130, seed=5, n_requested=120)
        t0 = time.monotonic()
        store = parse_map(text)
        products = resolve_list(parse_list_lines("\n".join(requested)), store)
        planner, listed, optimized, kl, ko = compare(store, products)
        elapsed = time.monotonic() - t0
        self.assertLess(elapsed, 60.0, f"took {elapsed:.1f}s")
        self.assertEqual(sorted(s.pid for s in optimized[1:-1]), sorted(requested))
        self.assertLessEqual(ko.distance_m, kl.distance_m)


if __name__ == "__main__":
    unittest.main()
