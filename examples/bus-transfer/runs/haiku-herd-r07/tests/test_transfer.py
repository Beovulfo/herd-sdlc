"""C2: a change between buses needs at least the change time; the same bus needs none."""

import unittest

from tests import support as S


def doc(r2_times, min_transfer=None, depart="08:00", r1_times=None):
    d = {
        "stops": ["A", "B", "C"],
        "routes": [
            {"id": "R1", "stops": ["A", "B"], "trips": [r1_times or ["08:00", "08:10"]]},
            {"id": "R2", "stops": ["B", "C"], "trips": [r2_times]},
        ],
        "query": {"from": "A", "to": "C", "depart": depart},
    }
    if min_transfer is not None:
        d["min_transfer_min"] = min_transfer
    return d


class TestTransfer(unittest.TestCase):
    def test_change_under_three_minutes_is_not_used(self):
        code, out, err = S.run_doc(doc(["08:12", "08:20"]))
        self.assertEqual(code, 1, out)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("no journey:"), err)

    def test_exactly_three_minutes_is_allowed(self):
        code, out, err = S.run_doc(doc(["08:13", "08:21"]))
        self.assertEqual(code, 0, err)
        self.assertIn("board R2 at B 08:13\n", out)
        self.assertTrue(out.endswith("arrive C 08:21\n"), out)

    def test_setting_changes_the_change_time(self):
        # R1 reaches B at 08:10.
        code, _, _ = S.run_doc(doc(["08:13", "08:21"], min_transfer=4))
        self.assertEqual(code, 1)
        code, out, err = S.run_doc(doc(["08:14", "08:22"], min_transfer=4))
        self.assertEqual(code, 0, err)
        code, out, err = S.run_doc(doc(["08:14", "08:22"], min_transfer=5))
        self.assertEqual(code, 1, out)
        code, out, err = S.run_doc(doc(["08:15", "08:23"], min_transfer=5))
        self.assertEqual(code, 0, err)

    def test_zero_change_time_allows_same_minute(self):
        code, out, err = S.run_doc(doc(["08:10", "08:20"], min_transfer=0))
        self.assertEqual(code, 0, err)
        self.assertIn("board R2 at B 08:10\n", out)

    def test_same_bus_needs_no_change_time(self):
        d = {
            "stops": ["A", "B", "C"],
            "routes": [{"id": "R1", "stops": ["A", "B", "C"], "trips": [["08:00", "08:10", "08:11"]]}],
            "query": {"from": "A", "to": "C", "depart": "08:00"},
            "min_transfer_min": 30,
        }
        code, out, err = S.run_doc(d)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "depart 08:00 from A\nboard R1 at A 08:00\nalight R1 at C 08:11\narrive C 08:11\n")

    def test_first_boarding_needs_no_change_time(self):
        d = {
            "min_transfer_min": 30,
            "stops": ["A", "B"],
            "routes": [{"id": "R1", "stops": ["A", "B"], "trips": [["08:09", "08:10"]]}],
            "query": {"from": "A", "to": "B", "depart": "08:09"},
        }
        code, out, err = S.run_doc(d)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "depart 08:09 from A\nboard R1 at A 08:09\nalight R1 at B 08:10\narrive B 08:10\n")


if __name__ == "__main__":
    unittest.main()
