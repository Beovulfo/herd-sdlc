"""C3: default 3 minute change time; 2 minutes refused, 3 minutes taken; staying on a bus needs none."""

import unittest

from tests import support as S


def net_with_connection(second_departure):
    return ("stop A Alpha\nstop B Beta\nstop C Gamma\n"
            "trip R1 A@08:00 B@08:10\n"
            f"trip R2 B@{second_departure} C@08:30\n")


class ChangeTimeTest(unittest.TestCase):
    def test_two_minute_change_refused_by_default(self):
        result = S.run_cli_text(net_with_connection("08:12"), "A", "C", "08:00")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("No journey possible", result.stdout)

    def test_three_minute_change_taken_by_default(self):
        result = S.run_cli_text(net_with_connection("08:13"), "A", "C", "08:00")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Change at B", result.stdout)
        self.assertIn("Arrive C at 08:30", result.stdout)

    def test_min_change_option_changes_result(self):
        five = S.run_cli_text(net_with_connection("08:13"), "A", "C", "08:00", min_change=5)
        self.assertEqual(five.returncode, 2, five.stdout)
        zero = S.run_cli_text(net_with_connection("08:12"), "A", "C", "08:00", min_change=0)
        self.assertEqual(zero.returncode, 0, zero.stderr)
        self.assertIn("Arrive C at 08:30", zero.stdout)

    def test_staying_on_the_same_bus_needs_no_change_time(self):
        text = "stop A Alpha\nstop B Beta\nstop C Gamma\ntrip R1 A@08:00 B@08:10 C@08:20\n"
        result = S.run_cli_text(text, "A", "C", "08:00", min_change=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Change at", result.stdout)
        self.assertIn("Arrive C at 08:20", result.stdout)


if __name__ == "__main__":
    unittest.main()
