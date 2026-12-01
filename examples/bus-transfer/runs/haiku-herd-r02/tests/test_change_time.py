"""C4: the change time is 3 minutes by default; staying on a trip needs none."""
import unittest

from tests.test_support import cli_on

STOPS = [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Bravo"}, {"id": "C", "name": "Charlie"}]


def net(second_bus):
    return {"stops": STOPS, "routes": [
        {"id": "R1", "stops": ["A", "B"], "trips": [{"id": "t1", "times": ["08:00", "08:10"]}]},
        {"id": "R2", "stops": ["B", "C"], "trips": [{"id": "u1", "times": [second_bus, "08:30"]}]},
    ]}


class ChangeTime(unittest.TestCase):
    def test_two_minutes_fifty_nine_seconds_refused(self):
        proc = cli_on(net("08:12:59"), ["A", "C", "08:00"])
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        self.assertIn("No journey possible", proc.stdout)

    def test_exactly_three_minutes_accepted(self):
        proc = cli_on(net("08:13"), ["A", "C", "08:00"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Change at B (wait 3 min)", proc.stdout.splitlines())

    def test_same_trip_needs_no_change_time(self):
        raw = {"stops": STOPS, "routes": [
            {"id": "R1", "stops": ["A", "B", "C"], "trips": [{"id": "t1", "times": ["08:00", "08:10", "08:12"]}]}]}
        proc = cli_on(raw, ["A", "C", "08:00", "--min-change", "10"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.count("Take "), 1)
        self.assertIn("Arrive C at 08:12", proc.stdout.splitlines())

    def test_min_change_option_raises_the_floor(self):
        proc = cli_on(net("08:13"), ["A", "C", "08:00", "--min-change", "5"])
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        proc = cli_on(net("08:15"), ["A", "C", "08:00", "--min-change", "5"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Change at B (wait 5 min)", proc.stdout.splitlines())

    def test_min_change_below_three_is_refused(self):
        proc = cli_on(net("08:13"), ["A", "C", "08:00", "--min-change", "2"])
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertEqual(len(proc.stderr.strip().splitlines()), 1)

    def test_first_bus_at_start_needs_no_change_time(self):
        proc = cli_on(net("08:00"), ["A", "B", "08:00"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines()[0], "Depart A at 08:00")


if __name__ == "__main__":
    unittest.main()
