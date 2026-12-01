"""Other-reading attack: each way a person can describe the timetable and the query is served
by the program itself: timetable as stop times per trip or as flat legs; times as H:MM, HH:MM,
or past midnight (25:10). Inputs here are written by hand, with no project code."""
import unittest

from tests import _gen as g
import planner

TRIP_FORM_PADDED = """stop A a
stop B b
stop C c
route R A B C
trip T R 08:00 08:10 08:20
trip U R 08:30 08:40 08:50
query A C 08:00
"""

TRIP_FORM_SHORT = """stop A a
stop B b
stop C c
route R A B C
trip T R 8:00 8:10 8:20
trip U R 8:30 8:40 8:50
query A C 8:00
"""

FLAT_LEGS = """stop A a
stop B b
stop C c
conn T A 08:00 B 08:10
conn T B 08:10 C 08:20
conn U A 08:30 B 08:40
conn U B 08:40 C 08:50
query A C 08:00
"""

OVERNIGHT = """stop A a
stop B b
route R A B
trip N R 23:50 25:10
query A B 23:45
"""


def result(text):
    net, (a, b, d) = planner.load(text)
    got = planner.plan(net, a, b, d, 3)
    return None if got is None else g.fmt(got[0])


class Readings(unittest.TestCase):
    def test_trip_form_and_flat_legs_agree(self):
        self.assertEqual(result(TRIP_FORM_PADDED), "08:20")
        self.assertEqual(result(FLAT_LEGS), "08:20")

    def test_padded_and_unpadded_times_agree(self):
        self.assertEqual(result(TRIP_FORM_SHORT), result(TRIP_FORM_PADDED))
        self.assertEqual(result(TRIP_FORM_SHORT.replace("query A C 8:00", "query A C 08:00")), "08:20")

    def test_past_midnight_times_and_query(self):
        self.assertEqual(result(OVERNIGHT), "25:10")
        self.assertEqual(result(OVERNIGHT.replace("query A B 23:45", "query A B 23:50")), "25:10")
        self.assertIsNone(result(OVERNIGHT.replace("query A B 23:45", "query A B 24:00")))
        self.assertIsNone(result(OVERNIGHT.replace("query A B 23:45", "query A B 25:11")))

    def test_every_reading_runs_through_cli_without_refusal(self):
        for text, code, last in ((TRIP_FORM_PADDED, 0, "arrive 08:20"), (TRIP_FORM_SHORT, 0, "arrive 08:20"),
                                 (FLAT_LEGS, 0, "arrive 08:20"), (OVERNIGHT, 0, "arrive 25:10")):
            res = g.run_cli(g.write_tmp(text))
            with self.subTest(last=last):
                self.assertEqual(res.returncode, code, res.stderr)
                self.assertEqual(res.stdout.splitlines()[-1], last)


if __name__ == "__main__":
    unittest.main()
