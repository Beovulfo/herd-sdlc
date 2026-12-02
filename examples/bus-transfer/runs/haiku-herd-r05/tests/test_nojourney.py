"""C5: when no journey exists the answer is clear: exit 3, one stderr line, no traceback."""

import os
import random
import tempfile
import unittest

from tests.support import ROOT, brute, bundle_text, cli, date_of, model, planner_query, random_model, random_query, CAL_WK, CAL_WE


def write(text):
    d = tempfile.mkdtemp()
    path = os.path.join(d, "case.in")
    with open(path, "w") as f:
        f.write(text)
    return path


def expect_no_journey(test, result, src, dst):
    test.assertEqual(result.returncode, 3, result.stderr)
    test.assertEqual(result.stdout, "")
    lines = result.stderr.strip().split("\n")
    test.assertEqual(len(lines), 1, result.stderr)
    test.assertTrue(lines[0].startswith(f"no journey from {src} to {dst} departing "), lines[0])
    test.assertNotIn("Traceback", result.stderr)


class TestNoJourney(unittest.TestCase):
    def base(self, trips, calendar=None, depart=8 * 3600):
        stops = {"A": "Alpha", "B": "Bravo", "C": "Charlie"}
        m = model(stops, trips, calendar)
        return m, bundle_text(m, "A", "C", depart)

    def test_unreachable_stop(self):
        trips = [("T1", "R1", "ALL", [("A", 28800, 28800), ("B", 29400, 29400)])]
        m, text = self.base(trips)
        path = write(text)
        expect_no_journey(self, cli(path), "A", "C")

    def test_last_bus_already_gone(self):
        trips = [("T1", "R1", "ALL", [("A", 7 * 3600, 7 * 3600), ("C", 7 * 3600 + 900, 7 * 3600 + 900)])]
        m, text = self.base(trips, depart=8 * 3600)
        expect_no_journey(self, cli(write(text)), "A", "C")

    def test_transfer_too_short(self):
        trips = [
            ("T1", "R1", "ALL", [("A", 28800, 28800), ("B", 30600, 30600)]),
            ("T2", "R2", "ALL", [("B", 30720, 30720), ("C", 31500, 31500)]),
        ]
        m, text = self.base(trips)
        expect_no_journey(self, cli(write(text)), "A", "C")

    def test_no_service_on_the_date(self):
        trips = [("T1", "R1", "WK", [("A", 28800, 28800), ("C", 30000, 30000)])]
        m = model({"A": "Alpha", "C": "Charlie"}, trips, {"WK": CAL_WK, "WE": CAL_WE})
        text = bundle_text(m, "A", "C", 8 * 3600, date="2026-12-05")  # a Saturday: only WK runs
        expect_no_journey(self, cli(write(text)), "A", "C")

    def test_planner_agrees_with_plain_search_on_random_networks(self):
        for seed in range(150):
            rng = random.Random(10_000 + seed)
            m = random_model(rng, n_stops=rng.randint(2, 6), n_trips=rng.randint(1, 6))
            src, dst, depart, date = random_query(rng, m)
            want = brute(m, src, dst, depart, date_of(date))
            got = planner_query(m, src, dst, depart, date)
            self.assertEqual(got is None, want is None, f"seed {seed}: refusal disagrees with plain search")


if __name__ == "__main__":
    unittest.main()
