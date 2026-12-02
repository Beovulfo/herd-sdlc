"""C1 scale: a very big store, 500x500 cells with 30 products, must finish within 60 seconds."""

import os
import random
import tempfile
import time
import unittest

from routeopt import prepare, route_events
from tests.support import parse_grid, random_map, run_cli


class Scale(unittest.TestCase):
    def test_500_by_500_within_60_seconds(self):
        rng = random.Random(42)
        m, lst, req = random_map(rng, 500, 500, 0.2, 60, 30)
        self.assertEqual(len(req), 30)
        with tempfile.TemporaryDirectory() as tmp:
            map_path = os.path.join(tmp, "big.map")
            list_path = os.path.join(tmp, "big.list")
            with open(map_path, "w") as f:
                f.write(m)
            with open(list_path, "w") as f:
                f.write(lst)
            start = time.perf_counter()
            res = run_cli(map_path, list_path, "--summary", timeout=60)
            elapsed = time.perf_counter() - start
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertLess(elapsed, 60.0)
        self.assertEqual(len(res.stdout.strip().split("\n")), 3)

    def test_500_by_500_route_is_valid(self):
        rng = random.Random(43)
        m, lst, req = random_map(rng, 500, 500, 0.2, 60, 30)
        plan = prepare(m, lst)
        walk, rows, cols, start, products = parse_grid(m)
        events = list(route_events(plan, "optimized"))
        self.assertEqual(sorted(e["item"] for e in events if e["event"] == "pick"), sorted(req))
        self.assertEqual(tuple(events[-1]["position"]), start)


if __name__ == "__main__":
    unittest.main()
