"""one-bad-part: a broken entry the request asks for fails; an entry that cannot change any answer may be skipped."""

import os
import tempfile
import unittest

from tests.support import ROOT, bundle_text, cli, model

OWNED_REFUSE = os.path.join(ROOT, ".herd", "tasks", "journey-planner", "owned", "refuse", "badrow.in")


def write(text):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "x.in")
    with open(p, "w") as f:
        f.write(text)
    return p


class TestOneBadPart(unittest.TestCase):
    def base(self, extra_trips=()):
        stops = {"A": "Alpha", "B": "Bravo", "Z": "Zulu"}
        trips = [("T1", "R1", "ALL", [("A", 28800, 28800), ("B", 29400, 29400)])] + list(extra_trips)
        return model(stops, trips)

    def test_malformed_requested_row_fails_clearly(self):
        # owned/refuse/badrow.in has a malformed arrival time on a row that decides the answer
        r = cli(OWNED_REFUSE)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("bad stop_times line", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_malformed_row_of_the_only_bus_is_not_skipped(self):
        text = bundle_text(self.base(), "A", "B", 28800)
        text = text.replace("T1,2,B,08:10:00,08:10:00", "T1,2,B,8h10,08:10:00")
        r = cli(write(text))
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("bad stop_times line", r.stderr)

    def test_trip_without_stop_times_is_skipped_and_answer_stands(self):
        # T9 is listed in [trips] with no stops; it cannot change any answer
        m = self.base(extra_trips=[("T9", "R1", "ALL", [])])
        r = cli(write(bundle_text(m, "A", "B", 28800)))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ARRIVE 08:10:00", r.stdout)

    def test_unserved_stop_in_the_stops_table_does_not_matter(self):
        # Z is in [stops] and served by no trip; the A to B answer is unaffected
        r = cli(write(bundle_text(self.base(), "A", "B", 28800)))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Z", r.stdout)


if __name__ == "__main__":
    unittest.main()
