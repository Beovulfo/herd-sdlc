import unittest

from tests.support import run_cli, write_temp


class CollisionTests(unittest.TestCase):
    def test_distinct_stops_sharing_a_name_are_both_kept(self):
        text = (
            "stop M1 Market\nstop M2 Market\nstop X\n"
            "route R\ntrip T1 X 08:00 M1 08:10\n"
            "route S\ntrip T2 X 08:00 M2 08:20\n"
        )
        path = write_temp(text)
        by_id = run_cli([path, "X", "M2", "08:00"])
        self.assertEqual(by_id.returncode, 0, by_id.stderr)
        self.assertEqual(by_id.stdout, "arrive 08:20\nride S T2 X 08:00 -> M2 08:20\n")
        by_name = run_cli([path, "X", "Market", "08:00"])
        self.assertEqual(by_name.returncode, 2)
        self.assertIn("shared by 2 stops", by_name.stderr)

    def test_same_route_id_on_two_lines_counts_both(self):
        text = "stop A\nstop B\nstop C\nroute R1\ntrip T1 A 08:00 B 08:10\nroute R1\ntrip T2 B 08:15 C 08:25\n"
        result = run_cli([write_temp(text), "A", "C", "08:00"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout,
            "arrive 08:25\nride R1 T1 A 08:00 -> B 08:10\nchange at B\nride R1 T2 B 08:15 -> C 08:25\n",
        )

    def test_two_trips_at_the_same_time_are_both_usable(self):
        text = "stop A\nstop B\nroute R\ntrip T1 A 08:00 B 08:10\nroute S\ntrip T2 A 08:00 B 08:05\n"
        result = run_cli([write_temp(text), "A", "B", "08:00"])
        self.assertEqual(result.stdout, "arrive 08:05\nride S T2 A 08:00 -> B 08:05\n")

    def test_same_trip_id_with_different_data_is_refused(self):
        text = (
            "stop A\nstop B\nroute R\n"
            "trip T1 A 08:00 B 08:10\ntrip T1 A 09:00 B 09:10\n"
        )
        result = run_cli([write_temp(text), "A", "B", "08:00"])
        self.assertEqual(result.returncode, 2)
        self.assertIn("trip T1 is given twice", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_same_stop_id_with_different_names_is_refused(self):
        text = "stop A Central\nstop A Market\nstop B\nroute R\ntrip T1 A 08:00 B 08:10\n"
        result = run_cli([write_temp(text), "A", "B", "08:00"])
        self.assertEqual(result.returncode, 2)
        self.assertIn("given twice with different names", result.stderr)


if __name__ == "__main__":
    unittest.main()
