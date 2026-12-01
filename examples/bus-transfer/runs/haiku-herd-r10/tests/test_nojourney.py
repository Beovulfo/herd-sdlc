"""C4: a journey that is not possible is reported clearly; the answer is fast."""
import unittest

from tests import _gen as g
import planner

TEXT = """stop A a
stop B b
stop C c
stop Z z
route R A B
route Q B C
trip T R 08:00 08:10
trip U Q 08:11 08:20
query A C 07:00
"""


class NoJourney(unittest.TestCase):
    def test_unreachable_stop(self):
        net, _ = planner.load(TEXT)
        self.assertIsNone(planner.plan(net, "A", "Z", 0, 3))

    def test_too_late(self):
        net, _ = planner.load(TEXT)
        self.assertIsNone(planner.plan(net, "A", "C", 8 * 60 + 1, 3))

    def test_change_time_blocks_the_only_connection(self):
        net, _ = planner.load(TEXT)
        # U leaves B at 08:11, bus T arrives at 08:10: a 1 minute change is too short
        self.assertIsNone(planner.plan(net, "A", "C", 7 * 60, 2))
        self.assertIsNotNone(planner.plan(net, "A", "C", 7 * 60, 1))

    def test_cli_prints_clear_message_and_exit_3(self):
        path = g.write_tmp(TEXT.replace("query A C 07:00", "query A Z 07:00"))
        res = g.run_cli(path)
        self.assertEqual(res.returncode, 3)
        self.assertEqual(res.stdout, "")
        self.assertIn("no journey possible from A to Z departing 07:00", res.stderr)
        self.assertNotIn("Traceback", res.stderr)

    def test_start_equal_to_destination_is_not_an_error(self):
        path = g.write_tmp(TEXT.replace("query A C 07:00", "query A A 07:00"))
        res = g.run_cli(path)
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stdout, "arrive 07:00\n")


if __name__ == "__main__":
    unittest.main()
