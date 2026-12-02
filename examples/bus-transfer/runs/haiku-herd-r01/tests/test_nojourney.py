"""C5: an impossible journey prints 'No journey possible' and exits 2."""

import unittest

from tests import support as S


class NoJourneyTest(unittest.TestCase):
    def test_unreachable_destination(self):
        text = "stop A Alpha\nstop B Beta\nstop D Delta\ntrip R1 A@08:00 B@08:10\n"
        result = S.run_cli_text(text, "A", "D", "07:00")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout.strip(),
                         "No journey possible from A to D departing 07:00")
        self.assertEqual(result.stderr, "")

    def test_departure_too_late(self):
        text = "stop A Alpha\nstop B Beta\ntrip R1 A@08:00 B@08:10\n"
        result = S.run_cli_text(text, "A", "B", "08:01")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("No journey possible", result.stdout)

    def test_network_without_trips(self):
        text = "stop A Alpha\nstop B Beta\n"
        result = S.run_cli_text(text, "A", "B", "08:00")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("No journey possible", result.stdout)

    def test_journey_exists_when_departure_is_on_time(self):
        text = "stop A Alpha\nstop B Beta\ntrip R1 A@08:00 B@08:10\n"
        result = S.run_cli_text(text, "A", "B", "08:00")
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
