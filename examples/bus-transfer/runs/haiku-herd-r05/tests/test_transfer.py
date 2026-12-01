"""C2: a change needs at least MIN_CHANGE (3 minutes); the same bus needs none."""

import os
import tempfile
import unittest

from planner.search import MIN_CHANGE
from tests.support import bundle_text, cli, model, planner_query

EIGHT = 8 * 3600


def net(second_dep):
    """A 08:05 -> B arrives 08:30 on T1. T2 leaves B at second_dep for D (arrives 09:10)."""
    stops = {"A": "Alpha", "B": "Bravo", "C": "Charlie", "D": "Delta"}
    trips = [
        ("T1", "R1", "ALL", [("A", EIGHT + 300, EIGHT + 300), ("B", EIGHT + 1800, EIGHT + 1800)]),
        ("T2", "R2", "ALL", [("B", second_dep, second_dep), ("D", 9 * 3600 + 600, 9 * 3600 + 600)]),
    ]
    return model(stops, trips)


class TestTransfer(unittest.TestCase):
    def test_change_two_minutes_short_is_refused(self):
        self.assertIsNone(planner_query(net(EIGHT + 1800 + 120), "A", "D", EIGHT))

    def test_change_exactly_minimum_is_allowed(self):
        self.assertEqual(MIN_CHANGE, 180)
        text = planner_query(net(EIGHT + 1800 + MIN_CHANGE), "A", "D", EIGHT)
        self.assertIsNotNone(text)
        self.assertIn("CHANGE stop=B arrive=08:30:00 depart=08:33:00", text)

    def test_same_bus_needs_no_change_time(self):
        # T1 reaches B at 08:30 and goes on to C at 08:31: staying on the bus needs no buffer.
        stops = {"A": "Alpha", "B": "Bravo", "C": "Charlie"}
        trips = [("T1", "R1", "ALL", [("A", EIGHT, EIGHT), ("B", EIGHT + 1800, EIGHT + 1800),
                                      ("C", EIGHT + 1860, EIGHT + 1860)])]
        text = planner_query(model(stops, trips), "A", "C", EIGHT)
        self.assertEqual(text.count("LEG "), 1)
        self.assertNotIn("CHANGE", text)

    def test_departure_from_start_needs_no_buffer(self):
        text = planner_query(net(EIGHT + 1800 + MIN_CHANGE), "A", "B", EIGHT + 290)
        self.assertIn("LEG route=R1 trip=T1 board=A@08:05:00", text)

    def test_cli_exit_codes_follow_the_buffer(self):
        d = tempfile.mkdtemp()
        short = os.path.join(d, "short.in")
        ok = os.path.join(d, "ok.in")
        with open(short, "w") as f:
            f.write(bundle_text(net(EIGHT + 1800 + 120), "A", "D", EIGHT))
        with open(ok, "w") as f:
            f.write(bundle_text(net(EIGHT + 1800 + MIN_CHANGE), "A", "D", EIGHT))
        self.assertEqual(cli(short).returncode, 3)
        self.assertEqual(cli(ok).returncode, 0)


if __name__ == "__main__":
    unittest.main()
