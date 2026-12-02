"""C2: a change of bus needs at least the minimum change time (default 3 minutes)."""
import unittest

from tests import _gen as g
import planner

HAND = """stop A Alpha
stop B Beta
stop C Gamma
stop D Delta
route R1 A B C
route R2 B D
trip T1 R1 08:00 08:10 08:20
trip T2 R2 08:12 08:25
trip T3 R2 08:15 08:30
conn T4 C 08:23 D 08:28
query A D 07:55
"""


def arrival(text, mc):
    net, (a, b, d) = planner.load(text)
    res = planner.plan(net, a, b, d, mc)
    return None if res is None else g.fmt(res[0])


class Change(unittest.TestCase):
    def test_default_is_three_minutes(self):
        # change at C: bus arrives 08:20, next leaves 08:23 (exactly 3 minutes)
        self.assertEqual(arrival(HAND, 3), "08:28")

    def test_one_minute_short_is_refused(self):
        # with 4 minutes the 08:23 bus at C is too early; the next way is 08:30
        self.assertEqual(arrival(HAND, 4), "08:30")

    def test_zero_minutes_allows_the_quick_change_at_B(self):
        # with no minimum, T2 from B (08:12) is boarded right after 08:10
        self.assertEqual(arrival(HAND, 0), "08:25")

    def test_no_change_needed_to_stay_on_one_bus(self):
        for mc in (0, 3, 100):
            self.assertEqual(arrival(HAND.replace("query A D", "query A C"), mc), "08:20", mc)

    def test_first_boarding_needs_no_change_time(self):
        text = "stop A x\nstop B y\nroute R A B\ntrip T R 08:00 08:10\nquery A B 08:00\n"
        self.assertEqual(arrival(text, 100), "08:10")

    def test_minimum_is_applied_from_the_command_line(self):
        path = g.write_tmp(HAND)
        self.assertEqual(g.run_cli(path, "--min-change", "3").returncode, 0)
        self.assertEqual(g.run_cli(path, "--min-change", "4").stdout.splitlines()[-1], "arrive 08:30")


if __name__ == "__main__":
    unittest.main()
