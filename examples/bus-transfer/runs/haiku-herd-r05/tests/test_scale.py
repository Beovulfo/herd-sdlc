"""C4: a 5,000-stop, 40,000-trip, 800,000-stop_time feed loads and answers in time."""

import os
import tempfile
import time
import unittest

from planner.feed import build
from planner.search import NoJourney, Planner, render
from tests.support import ROOT, cli, model, recount, write_feed_dir, _tables  # noqa: F401

N_STOPS, N_ROUTES, TRIPS_PER_ROUTE, ARC = 5000, 400, 100, 20


def big_model():
    """A ring of 5,000 stops. Route r runs over 20 consecutive stops starting at 12*r.
    Half its trips run forward, half backward, every 10 minutes from 06:00."""
    stops = {f"S{i}": f"Stop {i}" for i in range(N_STOPS)}
    trips = []
    for r in range(N_ROUTES):
        start = (12 * r) % N_STOPS
        arc = [f"S{(start + k) % N_STOPS}" for k in range(ARC)]
        for k in range(TRIPS_PER_ROUTE):
            forward = k % 2 == 0
            order = arc if forward else list(reversed(arc))
            t0 = 6 * 3600 + (k // 2) * 600
            rows = []
            for hop, s in enumerate(order):
                t = t0 + hop * 120
                rows.append((s, t, t))
            trips.append((f"R{r}-{k}", f"R{r}", "ALL", rows))
    return model(stops, trips)


class TestScale(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = big_model()
        cls.dir = write_feed_dir(cls.m, tempfile.mkdtemp())
        cls.stop_times = sum(len(t[3]) for t in cls.m["trips"])
        cls.feed = build(_tables(cls.m, "S0", "S100"))

    def test_feed_has_the_size_claimed(self):
        self.assertEqual(len(self.m["trips"]), 40000)
        self.assertEqual(self.stop_times, 800000)
        self.assertEqual(len(self.m["stops"]), 5000)

    def test_cli_answers_on_the_big_feed_within_30_seconds(self):
        t0 = time.monotonic()
        r = cli("--feed", self.dir, "--from", "S0", "--to", "S100", "--depart", "06:00")
        took = time.monotonic() - t0
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLess(took, 30.0, f"CLI took {took:.1f} s")
        recount(r.stdout, self.m, "S0", "S100", 6 * 3600)

    def test_repeated_query_in_process_is_under_2_seconds(self):
        planner = Planner(self.feed)
        for dst in ("S100", "S60", "S19"):
            t0 = time.monotonic()
            j = planner.query("S0", dst, 6 * 3600)
            took = time.monotonic() - t0
            self.assertLess(took, 2.0, f"query to {dst} took {took:.2f} s")
            recount(render(j), self.m, "S0", dst, 6 * 3600)

    def test_unreachable_on_big_feed_is_refused_quickly(self):
        # S2500 is outside the ring's arc coverage at 4808..4999 only when queried from there;
        # S4999 sits in the uncovered gap, so nothing reaches it.
        t0 = time.monotonic()
        with self.assertRaises(NoJourney):
            Planner(self.feed).query("S0", "S4999", 6 * 3600)
        self.assertLess(time.monotonic() - t0, 30.0)


if __name__ == "__main__":
    unittest.main()
