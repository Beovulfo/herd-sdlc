"""Attack one-bad-part: a broken entry the journey does not use still refuses the file; a broken requested entry refuses."""
import copy
import os
import unittest

from tests.test_support import FIXTURES, cli_on, run_cli

GOOD = {"stops": [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Bravo"}, {"id": "C", "name": "Charlie"}],
        "routes": [
            {"id": "R1", "stops": ["A", "B"], "trips": [{"id": "t1", "times": ["08:00", "08:10"]}]},
            {"id": "R9", "stops": ["B", "C"], "trips": [{"id": "x", "times": ["09:00", "09:10"]}]},
        ]}


class OneBadPart(unittest.TestCase):
    def assertRefused(self, proc, needle=None):
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertEqual(len(proc.stderr.strip().splitlines()), 1, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        if needle:
            self.assertIn(needle, proc.stderr)

    def test_broken_route_off_the_journey_still_refuses_the_file(self):
        proc = run_cli([os.path.join(FIXTURES, "broken_route.json"), "A", "B", "08:00"])
        self.assertRefused(proc, "ZZ")

    def test_broken_route_off_the_journey_refused_in_memory_too(self):
        raw = copy.deepcopy(GOOD)
        raw["routes"][1]["trips"][0]["times"] = ["09:00"]
        self.assertRefused(cli_on(raw, ["A", "B", "08:00"]))

    def test_broken_requested_route_refuses(self):
        raw = copy.deepcopy(GOOD)
        raw["routes"][0]["trips"][0]["times"] = ["08:10", "08:00"]
        self.assertRefused(cli_on(raw, ["A", "B", "08:00"]), "back in time")

    def test_warning_never_stands_in_for_refusal(self):
        raw = copy.deepcopy(GOOD)
        raw["routes"][1]["stops"].append("NOPE")
        proc = cli_on(raw, ["A", "B", "08:00"])
        self.assertNotEqual(proc.returncode, 0)
        self.assertRefused(proc)


if __name__ == "__main__":
    unittest.main()
