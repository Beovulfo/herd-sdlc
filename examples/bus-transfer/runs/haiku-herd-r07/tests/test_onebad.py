"""Attack one-bad-part: a broken entry is refused with a clear message, never skipped
with exit 0 (a malformed route can change the answer, so it cannot be skipped)."""

import os
import unittest

from tests import support as S

ROOT = S.ROOT


class TestOneBad(unittest.TestCase):
    def test_requested_route_with_short_trip_is_refused(self):
        code, out, err = S.run_cli(os.path.join(ROOT, "tests", "fixtures", "short_trip.json"))
        self.assertEqual(code, 2, err)
        self.assertEqual(out, "")
        self.assertIn("error:", err)
        self.assertNotIn("Traceback", err)

    def test_malformed_route_off_the_path_is_still_refused(self):
        doc = {
            "stops": ["A", "B", "C"],
            "routes": [
                {"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]},
                {"id": "R9", "stops": ["B", "C"], "trips": [["08:00"]]},
            ],
            "query": {"from": "A", "to": "B", "depart": "08:00"},
        }
        code, out, err = S.run_doc(doc)
        self.assertEqual(code, 2, err)
        self.assertEqual(out, "")
        self.assertNotIn("Traceback", err)

    def test_success_never_carries_a_warning(self):
        doc = {
            "stops": ["A", "B"],
            "routes": [{"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}],
            "query": {"from": "A", "to": "B", "depart": "08:00"},
        }
        code, out, err = S.run_doc(doc)
        self.assertEqual(code, 0)
        self.assertEqual(err, "")


if __name__ == "__main__":
    unittest.main()
