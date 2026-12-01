"""C4 (clarity): no-journey results are distinct, in library and CLI."""

import os
import tempfile
import unittest

from busplanner import QueryError, REASON_MISSED_BY_TRANSFER, REASON_NO_SERVICE_AFTER, REASON_UNREACHABLE, plan
from tests.helpers import run_cli, write_json

NET = {
    "stops": [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Bravo"},
              {"id": "C", "name": "Charlie"}, {"id": "X", "name": "Xray"}],
    "routes": [
        {"id": "R1", "stops": ["A", "B"],
         "trips": [{"id": "T1", "times": ["08:05", "08:20:00"]}]},
        {"id": "R2", "stops": ["B", "C"],
         "trips": [{"id": "T2", "times": ["08:22:59", "08:40"]}]},
    ],
}


class TestNoJourney(unittest.TestCase):
    def test_unreachable(self):
        journey = plan(NET, "A", "X", "07:00")
        self.assertFalse(journey.found)
        self.assertEqual(journey.reason, REASON_UNREACHABLE)

    def test_too_late(self):
        journey = plan(NET, "A", "B", "09:00")
        self.assertFalse(journey.found)
        self.assertEqual(journey.reason, REASON_NO_SERVICE_AFTER)

    def test_missed_by_transfer(self):
        journey = plan(NET, "A", "C", "08:00")
        self.assertFalse(journey.found)
        self.assertEqual(journey.reason, REASON_MISSED_BY_TRANSFER)
        self.assertIsNone(journey.arrival)
        self.assertEqual(journey.legs, [])

    def test_unknown_stop_is_an_error_not_a_no_journey(self):
        with self.assertRaises(QueryError):
            plan(NET, "A", "Nowhere", "08:00")

    def test_the_three_reasons_are_distinct(self):
        reasons = {
            plan(NET, "A", "X", "07:00").reason,
            plan(NET, "A", "B", "09:00").reason,
            plan(NET, "A", "C", "08:00").reason,
        }
        self.assertEqual(len(reasons), 3)

    def test_cli_prints_no_journey_with_exit_two(self):
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            write_json(path, NET)
            for origin, dest, when in [("A", "X", "07:00"), ("A", "B", "09:00"),
                                       ("A", "C", "08:00")]:
                result = run_cli(path, origin, dest, when)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertTrue(result.stdout.startswith("no journey"), result.stdout)
                self.assertIn("reason:", result.stdout)
            result = run_cli(path, "A", "Nowhere", "08:00")
            self.assertEqual(result.returncode, 1)
            self.assertIn("unknown stop", result.stderr)
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main()
