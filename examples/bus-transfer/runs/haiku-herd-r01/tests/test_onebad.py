"""Attack one-bad-part: a broken requested or unrelated entry is refused with a clear message, never skipped."""

import unittest

from tests import support as S


class OneBadPartTest(unittest.TestCase):
    def test_broken_trip_refuses_whole_network_even_when_unrelated(self):
        text = ("stop A Alpha\nstop B Beta\nstop C Gamma\nstop Z Zed\n"
                "trip R1 A@08:00 B@08:10\n"
                "trip R2 C@09:00 Z@08:00\n")  # goes back in time
        result = S.run_cli_text(text, "A", "B", "07:00")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("backwards", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_broken_trip_with_unknown_stop_refused(self):
        text = "stop A Alpha\nstop B Beta\ntrip R1 A@08:00 B@08:10\ntrip R2 B@09:00 Q@09:10\n"
        result = S.run_cli_text(text, "A", "B", "07:00")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("unknown stop", result.stderr)

    def test_unreachable_stop_is_not_an_error(self):
        text = "stop A Alpha\nstop B Beta\nstop C Gamma\ntrip R1 A@08:00 B@08:10\n"
        result = S.run_cli_text(text, "A", "C", "07:00")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("No journey possible", result.stdout)
        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
