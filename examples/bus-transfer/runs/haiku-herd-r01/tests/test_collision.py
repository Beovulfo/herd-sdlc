"""Attack collision: distinct entries sharing a name or a value are all counted;
an entry given twice with different data is refused."""

import unittest

from tests import support as S
import planner


class CollisionTest(unittest.TestCase):
    def test_two_trips_same_route_same_times_both_counted(self):
        text = "stop A Alpha\nstop B Beta\ntrip R1 A@08:00 B@08:10\ntrip R1 A@08:00 B@08:10\n"
        net = planner.parse_network(text)
        self.assertEqual(len(net.trips), 2)
        result = S.run_cli_text(text, "A", "B", "07:00")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_same_id_same_name_repeat_accepted(self):
        net = planner.parse_network("stop A Alpha\nstop A Alpha\nstop B Beta\ntrip R1 A@08:00 B@08:10\n")
        self.assertEqual(len(net.stop_ids), 2)

    def test_same_id_two_names_refused(self):
        result = S.run_cli_text("stop A Alpha\nstop A Other\nstop B Beta\ntrip R1 A@08:00 B@08:10\n",
                                "A", "B", "08:00")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("two names", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_two_stops_sharing_a_name(self):
        text = ("stop X Central\nstop Y Central\nstop Z Zed\n"
                "trip R1 X@08:00 Z@08:10\ntrip R2 Y@08:00 Z@08:20\n")
        by_id = S.run_cli_text(text, "X", "Z", "07:00")
        self.assertEqual(by_id.returncode, 0, by_id.stderr)
        self.assertIn("Take R1 from X", by_id.stdout)
        by_name = S.run_cli_text(text, "Central", "Z", "07:00")
        self.assertEqual(by_name.returncode, 1, by_name.stdout)
        self.assertIn("ambiguous", by_name.stderr)


if __name__ == "__main__":
    unittest.main()
