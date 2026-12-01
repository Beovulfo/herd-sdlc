"""C5: fast. A network of 2000 stops, 200 routes and 200,000 stop-times runs in under 10 s."""

import json
import os
import random
import subprocess
import sys
import tempfile
import time
import unittest

from busplan.feed import load_feed, parse_time
from busplan.planner import plan
from tests.support import ROOT, hhmm


def big_feed(rng):
    n_stops, n_routes, route_len, trips_per_route = 2000, 200, 10, 100
    ids = [f"S{i}" for i in range(n_stops)]
    stops = [{"id": i, "name": f"Stop {i}"} for i in ids]
    routes = []
    for r in range(n_routes):
        seq = rng.sample(ids, route_len)
        trips = []
        for _ in range(trips_per_route):
            t = rng.randint(5 * 60, 22 * 60)
            entries = []
            for pos in range(route_len):
                if pos:
                    t += rng.randint(2, 5)
                entries.append(hhmm(t))
            trips.append(entries)
        routes.append({"id": f"R{r}", "stops": seq, "trips": trips})
    return {"stops": stops, "routes": routes}


class LargeNetwork(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = random.Random("scale")
        cls.feed = big_feed(rng)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "big.json")
        with open(cls.path, "w", encoding="utf-8") as fh:
            json.dump(cls.feed, fh)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_whole_cli_run_under_ten_seconds(self):
        begin = time.perf_counter()
        done = subprocess.run([sys.executable, "-m", "busplan", self.path, "--from", "S0",
                               "--to", "S1999", "--depart", "06:00"],
                              cwd=ROOT, capture_output=True, text=True)
        elapsed = time.perf_counter() - begin
        self.assertIn(done.returncode, (0, 1), done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        self.assertLess(elapsed, 10.0, f"CLI run took {elapsed:.2f} s")

    def test_twenty_queries_on_one_loaded_feed_under_ten_seconds(self):
        feed = load_feed(self.path)
        rng = random.Random("queries")
        begin = time.perf_counter()
        for _ in range(20):
            a, b = rng.sample(range(2000), 2)
            plan(feed, f"S{a}", f"S{b}", parse_time("06:00"), 180)
        elapsed = time.perf_counter() - begin
        self.assertLess(elapsed, 10.0, f"20 queries took {elapsed:.2f} s")


if __name__ == "__main__":
    unittest.main()
