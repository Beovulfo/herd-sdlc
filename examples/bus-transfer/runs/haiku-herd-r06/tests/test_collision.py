"""Two entries that share a name or a sequence both count; one identity given twice with different data is refused."""

import json
import os
import subprocess
import sys
import unittest

from tests.support import ROOT, run_cli_feed


class SameIdentity(unittest.TestCase):
    def test_duplicate_stop_id_is_refused(self):
        done = subprocess.run([sys.executable, "-m", "busplan",
                               os.path.join("tests", "fixtures", "dup_stop.json"),
                               "--from", "A", "--to", "B", "--depart", "08:00"],
                              cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("duplicate stop id", done.stderr)
        self.assertEqual(done.stdout, "")

    def test_duplicate_route_id_is_refused(self):
        route = {"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}
        feed = {"stops": [{"id": "A", "name": "A"}, {"id": "B", "name": "B"}],
                "routes": [route, dict(route, trips=[["09:00", "09:10"]])]}
        code, out, err = run_cli_feed(feed, ["--from", "A", "--to", "B", "--depart", "08:00"])
        self.assertEqual(code, 2)
        self.assertIn("duplicate route id", err)


class SharedNames(unittest.TestCase):
    FEED = {"stops": [{"id": "A", "name": "Hub"}, {"id": "B", "name": "Hub"},
                      {"id": "C", "name": "Central"}],
            "routes": [{"id": "R1", "stops": ["A", "C"], "trips": [["08:00", "08:20"]]},
                       {"id": "R2", "stops": ["B", "C"], "trips": [["08:00", "08:05"]]}]}

    def test_stops_with_the_same_name_are_both_kept_and_reachable_by_id(self):
        code, out, err = run_cli_feed(self.FEED, ["--from", "B", "--to", "C", "--depart", "07:00"])
        self.assertEqual(code, 0, err)
        self.assertIn("Leg 1: R2 B", out)
        code, out, err = run_cli_feed(self.FEED, ["--from", "A", "--to", "C", "--depart", "07:00"])
        self.assertIn("Leg 1: R1 A", out)

    def test_a_shared_name_is_refused_as_a_question(self):
        code, out, err = run_cli_feed(self.FEED, ["--from", "Hub", "--to", "C", "--depart", "07:00"])
        self.assertEqual(code, 2)
        self.assertIn("ambiguous", err)


class SameSequence(unittest.TestCase):
    def test_two_routes_with_the_same_stops_both_count(self):
        feed = {"stops": [{"id": "A", "name": "A"}, {"id": "B", "name": "B"}],
                "routes": [{"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:30"]]},
                           {"id": "R2", "stops": ["A", "B"], "trips": [["07:50", "08:05"]]}]}
        code, out, err = run_cli_feed(feed, ["--from", "A", "--to", "B", "--depart", "07:00",
                                             "--json"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["arrival"], "08:05:00")
        self.assertEqual(data["legs"][0]["route"], "R2")


if __name__ == "__main__":
    unittest.main()
