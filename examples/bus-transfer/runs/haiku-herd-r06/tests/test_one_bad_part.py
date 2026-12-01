"""A broken requested part fails clearly. A broken part anywhere in the feed fails the run: never exit 0."""

import os
import subprocess
import sys
import unittest

from tests.support import ROOT, run_cli_feed


class BrokenTrip(unittest.TestCase):
    def test_broken_trip_fixture_is_refused_and_named(self):
        done = subprocess.run([sys.executable, "-m", "busplan",
                               os.path.join("tests", "fixtures", "bad_trip.json"),
                               "--from", "A", "--to", "B", "--depart", "08:00"],
                              cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("R1", done.stderr)
        self.assertIn("go backwards", done.stderr)
        self.assertEqual(done.stdout, "")

    def test_broken_unrelated_route_still_refuses_the_run(self):
        feed = {"stops": [{"id": s, "name": s} for s in "ABCD"],
                "routes": [{"id": "OK", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]},
                           {"id": "BAD", "stops": ["C", "D"], "trips": [["09:00"]]}]}
        code, out, err = run_cli_feed(feed, ["--from", "A", "--to", "B", "--depart", "07:00"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("BAD", err)

    def test_a_refusal_is_never_a_success(self):
        feed = {"stops": [{"id": "A", "name": "A"}, {"id": "B", "name": "B"}],
                "routes": [{"id": "R1", "stops": ["A", "B"], "trips": [["08:10", "08:00"]]}]}
        code, out, err = run_cli_feed(feed, ["--from", "A", "--to", "B", "--depart", "07:00",
                                             "--json"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("go backwards", err)


if __name__ == "__main__":
    unittest.main()
