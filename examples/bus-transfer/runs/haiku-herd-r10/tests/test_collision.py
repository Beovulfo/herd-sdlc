"""Collision attack: distinct entries sharing a name, time or position are all counted;
one identity given twice with different data is refused."""
import os
import unittest

from tests import _gen as g
import planner

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DUP_STOP = os.path.join(ROOT, "tests", "fixtures", "dup_stop.txt")


class Collision(unittest.TestCase):
    def test_same_stop_id_with_different_names_is_refused(self):
        res = g.run_cli(DUP_STOP)
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        self.assertIn("defined twice with different names", res.stderr)

    def test_two_distinct_trips_with_identical_times_both_count(self):
        text = """stop A a
stop B b
route R1 A B
route R2 A B
trip T1 R1 08:00 08:10
trip T2 R2 08:00 08:10
query A B 07:00
"""
        net, (a, b, d) = planner.load(text)
        arrival, legs = planner.plan(net, a, b, d, 3)
        self.assertEqual(arrival, 8 * 60 + 10)
        self.assertEqual(len(legs), 1)
        # the same trip time on the other route also works if the first route is removed
        net2, (a2, b2, d2) = planner.load(text.replace("trip T1 R1 08:00 08:10\n", ""))
        self.assertEqual(planner.plan(net2, a2, b2, d2, 3)[0], 8 * 60 + 10)

    def test_two_stops_with_identical_names_both_count(self):
        text = """stop A Central
stop B Central
route R A B
trip T R 08:00 08:10
query A B 07:00
"""
        res = g.run_cli(g.write_tmp(text))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, "ride T A 08:00 B 08:10\narrive 08:10\n")

    def test_same_stop_repeated_with_same_name_is_accepted(self):
        text = """stop A Alpha
stop A Alpha
stop B b
route R A B
trip T R 08:00 08:10
query A B 07:00
"""
        res = g.run_cli(g.write_tmp(text))
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_repeated_trip_id_with_different_times_is_refused(self):
        text = """stop A a
stop B b
route R A B
trip T R 08:00 08:10
trip T R 09:00 09:10
query A B 07:00
"""
        res = g.run_cli(g.write_tmp(text))
        self.assertEqual(res.returncode, 1)
        self.assertIn("defined twice", res.stderr)


if __name__ == "__main__":
    unittest.main()
