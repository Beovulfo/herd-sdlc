"""Attack bad-input: every entry point (file, argument, record) gives one clear message and exit 1."""

import os
import tempfile
import unittest

from tests import support as S

GOOD = "stop A Alpha\nstop B Beta\ntrip R1 A@08:00 B@08:10\n"


def assert_clear_error(test, result):
    test.assertEqual(result.returncode, 1, result.stdout + result.stderr)
    test.assertEqual(result.stdout, "")
    test.assertNotIn("Traceback", result.stderr)
    test.assertEqual(len(result.stderr.strip().splitlines()), 1, result.stderr)
    test.assertTrue(result.stderr.startswith("error: "), result.stderr)


class BadInputTest(unittest.TestCase):
    def test_missing_file(self):
        result = S.run_cli("/nonexistent/network.txt", "A", "B", "08:00")
        assert_clear_error(self, result)

    def test_directory_instead_of_file(self):
        with tempfile.TemporaryDirectory() as d:
            result = S.run_cli(d, "A", "B", "08:00")
        assert_clear_error(self, result)

    def test_empty_file(self):
        assert_clear_error(self, S.run_cli_text("", "A", "B", "08:00"))

    def test_unknown_keyword(self):
        assert_clear_error(self, S.run_cli_text(GOOD + "bus R9 A@08:00 B@08:10\n", "A", "B", "08:00"))

    def test_stop_without_name(self):
        assert_clear_error(self, S.run_cli_text("stop A\nstop B Beta\n", "A", "B", "08:00"))

    def test_trip_with_one_stop(self):
        assert_clear_error(self, S.run_cli_text("stop A Alpha\ntrip R1 A@08:00\n", "A", "A", "08:00"))

    def test_bad_time_in_file(self):
        assert_clear_error(self, S.run_cli_text(GOOD.replace("08:10", "8.10"), "A", "B", "08:00"))

    def test_unknown_stop_in_trip(self):
        assert_clear_error(self, S.run_cli_text(GOOD.replace("B@", "Z@"), "A", "Z", "08:00"))

    def test_times_going_backwards(self):
        text = "stop A Alpha\nstop B Beta\ntrip R1 A@08:10 B@08:00\n"
        assert_clear_error(self, S.run_cli_text(text, "A", "B", "07:00"))

    def test_bad_stop_token(self):
        assert_clear_error(self, S.run_cli_text("stop A Alpha\nstop B Beta\ntrip R1 A08:00 B@08:10\n",
                                                "A", "B", "08:00"))

    def test_unknown_from_and_to(self):
        assert_clear_error(self, S.run_cli_text(GOOD, "Nowhere", "B", "08:00"))
        assert_clear_error(self, S.run_cli_text(GOOD, "A", "Nowhere", "08:00"))

    def test_bad_departure_time(self):
        assert_clear_error(self, S.run_cli_text(GOOD, "A", "B", "25:99"))
        assert_clear_error(self, S.run_cli_text(GOOD, "A", "B", "noon"))

    def test_negative_min_change(self):
        assert_clear_error(self, S.run_cli_text(GOOD, "A", "B", "08:00", min_change=-1))

    def test_non_numeric_min_change(self):
        path = S.write_text(GOOD)
        try:
            import subprocess, sys
            result = subprocess.run([sys.executable, S.PLANNER, path, "--from", "A", "--to", "B",
                                     "--depart", "08:00", "--min-change", "abc"],
                                    capture_output=True, text=True, cwd=S.ROOT)
        finally:
            os.unlink(path)
        assert_clear_error(self, result)

    def test_missing_arguments(self):
        path = S.write_text(GOOD)
        try:
            import subprocess, sys
            result = subprocess.run([sys.executable, S.PLANNER, path, "--from", "A"],
                                    capture_output=True, text=True, cwd=S.ROOT)
        finally:
            os.unlink(path)
        assert_clear_error(self, result)


if __name__ == "__main__":
    unittest.main()
