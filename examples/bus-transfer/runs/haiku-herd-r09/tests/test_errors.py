"""C6: bad input exits 2 with one stderr line and no traceback."""

import os
import tempfile
import unittest

from tests.helpers import run_cli

GOOD = """stop A
stop B
stop C
route R1 A B C
trip R1 08:00 08:10 08:20
"""


class TestErrors(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.good = self._write("good.txt", GOOD)

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, name, text):
        path = os.path.join(self._tmp.name, name)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        return path

    def assertRefused(self, *args, contains=None):
        result = run_cli(*args)
        self.assertEqual(result.returncode, 2, (args, result.stdout, result.stderr))
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)
        lines = result.stderr.splitlines()
        self.assertEqual(len(lines), 1, result.stderr)
        if contains:
            self.assertIn(contains, lines[0])

    def test_missing_file(self):
        self.assertRefused(os.path.join(self._tmp.name, "nope.txt"),
                           "--from", "A", "--to", "C", "--depart", "08:00")

    def test_empty_file(self):
        empty = self._write("empty.txt", "")
        self.assertRefused(empty, "--from", "A", "--to", "C", "--depart", "08:00")

    def test_not_utf8(self):
        path = os.path.join(self._tmp.name, "bin.txt")
        with open(path, "wb") as f:
            f.write(b"stop \xff\xfe\n")
        self.assertRefused(path, "--from", "A", "--to", "C", "--depart", "08:00")

    def test_malformed_line(self):
        bad = self._write("bad.txt", GOOD + "frobnicate R1\n")
        self.assertRefused(bad, "--from", "A", "--to", "C", "--depart", "08:00",
                           contains="line 6")

    def test_route_with_one_stop(self):
        bad = self._write("one.txt", "stop A\nroute R1 A\n")
        self.assertRefused(bad, "--from", "A", "--to", "A", "--depart", "08:00",
                           contains="line 2")

    def test_trip_with_wrong_number_of_times(self):
        bad = self._write("count.txt", GOOD.replace("08:10 08:20", "08:10"))
        self.assertRefused(bad, "--from", "A", "--to", "C", "--depart", "08:00",
                           contains="line 5")

    def test_unknown_stop_in_network_file(self):
        bad = self._write("stop.txt", GOOD + "route R2 A Z\n")
        self.assertRefused(bad, "--from", "A", "--to", "C", "--depart", "08:00")

    def test_unknown_from_stop(self):
        self.assertRefused(self.good, "--from", "Q", "--to", "C", "--depart", "08:00",
                           contains="unknown stop")

    def test_unknown_to_stop(self):
        self.assertRefused(self.good, "--from", "A", "--to", "Q", "--depart", "08:00",
                           contains="unknown stop")

    def test_bad_departure_times(self):
        for bad_time in ["25:99", "8.05", "08:05:30", "48:00", "tea", "24:60"]:
            self.assertRefused(self.good, "--from", "A", "--to", "C", "--depart", bad_time,
                               contains="bad time")

    def test_bad_time_in_timetable(self):
        bad = self._write("time.txt", GOOD.replace("08:10", "8:1x"))
        self.assertRefused(bad, "--from", "A", "--to", "C", "--depart", "08:00",
                           contains="bad time")

    def test_missing_arguments(self):
        self.assertRefused(self.good, "--from", "A", "--to", "C")

    def test_bad_min_change(self):
        for value in ["-1", "abc", "2.5"]:
            self.assertRefused(self.good, "--from", "A", "--to", "C", "--depart", "08:00",
                               "--min-change", value)

    def test_unknown_option(self):
        self.assertRefused(self.good, "--from", "A", "--to", "C", "--depart", "08:00",
                           "--fast")


if __name__ == "__main__":
    unittest.main()
