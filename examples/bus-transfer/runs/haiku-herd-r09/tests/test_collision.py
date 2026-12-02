"""Collisions: stops or routes that share a name, a value or a position both count;
the same id defined twice with different data is refused."""

import os
import tempfile
import unittest

from tests.helpers import ROOT, cli, run_cli


class TestCollision(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, text):
        path = os.path.join(self._tmp.name, "net.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def test_duplicate_stop_id_is_refused(self):
        result = run_cli(os.path.join(ROOT, "tests", "fixtures", "dup_stop.txt"),
                         "--from", "A", "--to", "B", "--depart", "08:00")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn("stop A is defined twice", result.stderr)
        self.assertIn("line 4", result.stderr)

    def test_two_stops_with_the_same_name_both_count(self):
        path = self._write("stop S1 Main St\nstop S2 Main St\n"
                           "route R S1 S2\nroute R2 S2 S1\n"
                           "trip R 08:00 08:10\ntrip R2 08:20 08:30\n")
        code, out, err = cli(path, "--from", "S1", "--to", "S2", "--depart", "08:00")
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "arrive 08:10\nride R S1 08:00 -> S2 08:10\n")

    def test_identical_trips_are_both_kept(self):
        path = self._write("stop A\nstop B\nstop C\nroute R A B C\n"
                           "trip R 08:00 08:10 08:20\ntrip R 08:00 08:10 08:20\n")
        code, out, err = cli(path, "--from", "A", "--to", "C", "--depart", "08:00")
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "arrive 08:20\nride R A 08:00 -> C 08:20\n")

    def test_two_routes_sharing_a_stop_can_change_there(self):
        path = self._write("stop A\nstop B\nstop C\nroute R1 A B\nroute R2 B C\n"
                           "trip R1 08:00 08:10\ntrip R2 08:13 08:25\n")
        code, out, err = cli(path, "--from", "A", "--to", "C", "--depart", "08:00")
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "arrive 08:25\nride R1 A 08:00 -> B 08:10\n"
                              "ride R2 B 08:13 -> C 08:25\n")

    def test_route_id_defined_twice_is_refused(self):
        path = self._write("stop A\nstop B\nroute R A B\ntrip R 08:00 08:10\n"
                           "route R B A\n")
        code, out, err = cli(path, "--from", "A", "--to", "B", "--depart", "08:00")
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("route R is defined twice", err)


if __name__ == "__main__":
    unittest.main()
