"""collision: distinct entries that share a name are all counted; one identity given two ways is refused."""

import os
import tempfile
import unittest

from planner.feed import build
from planner.search import Planner
from tests.support import ROOT, _tables, bundle_text, cli, model

OWNED_REFUSE = os.path.join(ROOT, ".herd", "tasks", "journey-planner", "owned", "refuse", "dupstop.in")


def write(text):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "x.in")
    with open(p, "w") as f:
        f.write(text)
    return p


class TestCollision(unittest.TestCase):
    def two_stops_one_name(self):
        """B1 and B2 are different stops both called 'Bridge Street'; T2 serves only B2."""
        stops = {"B1": "Bridge Street", "B2": "Bridge Street", "A": "Alpha", "D": "Depot"}
        trips = [
            ("T1", "R1", "ALL", [("A", 28800, 28800), ("B1", 29400, 29400), ("D", 30000, 30000)]),
            ("T2", "R2", "ALL", [("A", 28800, 28800), ("B2", 29400, 29400)]),
        ]
        return bundle_text(model(stops, trips))

    def test_name_shared_by_two_stops_is_refused_but_ids_work(self):
        p = write(self.two_stops_one_name())
        r = cli(p, "--from", "A", "--to", "Bridge Street", "--depart", "08:00")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("ambiguous destination stop name", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        r = cli(p, "--from", "A", "--to", "B2", "--depart", "08:00")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("alight=B2@08:10:00", r.stdout)

    def test_identical_trips_with_same_times_are_both_kept(self):
        stops = {"A": "Alpha", "B": "Bravo"}
        same = [("A", 28800, 28800), ("B", 29400, 29400)]
        trips = [("T1", "R1", "ALL", same), ("T2", "R2", "ALL", list(same))]
        feed = build(_tables(model(stops, trips), "A", "B"))
        self.assertEqual(len(Planner(feed).trips), 2)

    def test_same_row_given_twice_is_accepted(self):
        text = self.two_stops_one_name().replace(
            "T1,1,A,08:00:00,08:00:00", "T1,1,A,08:00:00,08:00:00\nT1,1,A,08:00:00,08:00:00")
        r = cli(write(text), "--from", "A", "--to", "D", "--depart", "08:00")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_same_stop_id_with_two_names_is_refused(self):
        stops = {"A": "Alpha", "B": "Bravo"}
        text = bundle_text(model(stops, [("T1", "R1", "ALL", [("A", 1, 1), ("B", 2, 2)])]), "A", "B", 0)
        text = text.replace("B,Bravo", "B,Bridge Street\nB,Bravo")
        r = cli(write(text))
        self.assertEqual(r.returncode, 1)
        self.assertIn("stop_id B is given twice with different names", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_contradictory_refuse_file_is_refused(self):
        # owned/refuse/dupstop.in gives stop B two different names
        r = cli(OWNED_REFUSE)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("stop_id B is given twice with different names", r.stderr)
        self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
