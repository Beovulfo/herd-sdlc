"""C5: impossible journeys print 'No journey possible' and exit 3; bad input exits 2 and names the stop."""
import json
import unittest

from tests.test_support import cli_on

STOPS = [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Bravo"},
         {"id": "C", "name": "Charlie"}, {"id": "D", "name": "Delta"}]
BASE = {"stops": STOPS, "routes": [
    {"id": "R1", "stops": ["A", "B"], "trips": [{"id": "t1", "times": ["08:00", "08:10"]}]},
    {"id": "R2", "stops": ["B", "C"], "trips": [{"id": "u1", "times": ["08:12", "08:30"]}]},
]}


class NoJourney(unittest.TestCase):
    def assertNoJourney(self, proc, *names):
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        self.assertIn("No journey possible", proc.stdout)
        for name in names:
            self.assertIn(name, proc.stdout)
        self.assertEqual(proc.stderr, "")
        self.assertNotIn("Traceback", proc.stdout + proc.stderr)

    def test_unreachable_destination(self):
        self.assertNoJourney(cli_on(BASE, ["A", "D", "08:00"]), "A", "D", "08:00")

    def test_departure_too_late(self):
        self.assertNoJourney(cli_on(BASE, ["A", "C", "09:00"]), "A", "C", "09:00")

    def test_only_connection_violates_change_time(self):
        raw = json.loads(json.dumps(BASE))
        raw["routes"][1]["trips"][0]["times"] = ["08:12:59", "08:30"]
        proc = cli_on(raw, ["A", "C", "08:00"])
        self.assertNoJourney(proc, "A", "C", "08:00")
        self.assertIn("change", proc.stdout)

    def test_empty_network_with_stops_only(self):
        raw = {"stops": STOPS, "routes": []}
        self.assertNoJourney(cli_on(raw, ["A", "B", "08:00"]), "A", "B")

    def test_json_says_found_false_with_reason(self):
        proc = cli_on(BASE, ["A", "D", "08:00"], json_out=True)
        self.assertEqual(proc.returncode, 3)
        got = json.loads(proc.stdout)
        self.assertFalse(got["found"])
        self.assertTrue(got["reason"])

    def test_unknown_stop_is_bad_input_naming_it(self):
        proc = cli_on(BASE, ["A", "ZZ-NOPE", "08:00"])
        self.assertEqual(proc.returncode, 2)
        self.assertIn("ZZ-NOPE", proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertNotIn("Traceback", proc.stderr)


if __name__ == "__main__":
    unittest.main()
