import os
import tempfile
import unittest

from tests.support import run_cli, write_temp

GOOD = "stop A\nstop B\nroute R\ntrip T1 A 08:00 B 08:10\n"


class BadInputTests(unittest.TestCase):
    def assert_clean_refusal(self, result):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, "")
        if result.stderr.startswith("error: "):
            self.assertEqual(len(result.stderr.strip().splitlines()), 1, result.stderr)
        else:
            # argparse usage errors: usage text, then one "error:" line
            self.assertIn(": error: ", result.stderr, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_network_file_entry_point(self):
        empty = write_temp("")
        comments_only = write_temp("# nothing here\n")
        directory = tempfile.mkdtemp()
        binary = os.path.join(directory, "bin")
        with open(binary, "wb") as handle:
            handle.write(b"\xff\xfe\x00\x81garbage")
        malformed = write_temp("stop\n")
        bad_time = write_temp("stop A\nstop B\nroute R\ntrip T1 A 8oo B 08:10\n")
        unknown_stop = write_temp("stop A\nroute R\ntrip T1 A 08:00 Z 08:10\n")
        backwards = write_temp("stop A\nstop B\nroute R\ntrip T1 A 08:10 B 08:00\n")
        no_route = write_temp("stop A\nstop B\ntrip T1 A 08:00 B 08:10\n")
        odd_pairs = write_temp("stop A\nstop B\nroute R\ntrip T1 A 08:00 B\n")
        unknown_line = write_temp("stop A\nbus R\n")
        for path in [
            os.path.join(directory, "missing.txt"), directory, empty, comments_only, binary,
            malformed, bad_time, unknown_stop, backwards, no_route, odd_pairs, unknown_line,
        ]:
            with self.subTest(path=path):
                self.assert_clean_refusal(run_cli([path, "A", "B", "08:00"]))

    def test_arguments_entry_points(self):
        path = write_temp(GOOD)
        bad_departure = ["8am", "25", "08:61", "", "08:00:61"]
        for depart in bad_departure:
            with self.subTest(depart=depart):
                self.assert_clean_refusal(run_cli([path, "A", "B", depart]))
        self.assert_clean_refusal(run_cli([path, "A", "Q", "08:00"]))
        self.assert_clean_refusal(run_cli([path, "Q", "B", "08:00"]))
        self.assert_clean_refusal(run_cli([path, "A", "B", "08:00", "--min-transfer", "-1"]))
        self.assert_clean_refusal(run_cli([path, "A", "B", "08:00", "--min-transfer", "x"]))

    def test_wrong_argument_count(self):
        path = write_temp(GOOD)
        result = run_cli([path, "A", "B"])
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
