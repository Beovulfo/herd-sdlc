"""Attack other-reading: each way a person can read the inputs is served without the caller converting anything."""

import unittest

from tests import support as S

# Stops given by id and by name (name with spaces).
NAMED = ("stop G1 Gare du Nord\nstop G2 Mairie centre\nstop G3 Hopital\n"
         "trip R1 G1@08:00 G2@08:10\ntrip R1b G2@08:14 G3@08:30\n")

# Times as one time (bus does not wait) or as arrival/departure with a wait.
WAIT = "stop A Alpha\nstop B Beta\ntrip R1 A@08:00/08:02 B@08:10/08:10\n"
ONE = "stop A Alpha\nstop B Beta\ntrip R1 A@08:02 B@08:10\n"

# Several trips sharing one route name: each is its own bus.
SHARED = ("stop A Alpha\nstop B Beta\nstop C Gamma\n"
          "trip R1 A@08:00 B@08:10\ntrip R1 B@08:30 C@08:40\n")

# After midnight: hours past 24.
OVERNIGHT = "stop A Alpha\nstop B Beta\ntrip N1 A@25:10 B@25:30\n"


class ReadingsTest(unittest.TestCase):
    def assert_served(self, result, arrive=None):
        self.assertIn(result.returncode, (0,), f"rc {result.returncode}: {result.stderr}")
        self.assertNotIn("Traceback", result.stderr)
        if arrive:
            self.assertIn(arrive, result.stdout)

    def test_stop_by_id_and_by_name(self):
        by_id = S.run_cli_text(NAMED, "G1", "G3", "07:30")
        self.assert_served(by_id, "Arrive G3 at 08:30")
        by_name = S.run_cli_text(NAMED, "Gare du Nord", "Hopital", "07:30")
        self.assert_served(by_name, "Arrive G3 at 08:30")
        self.assertEqual(by_id.stdout, by_name.stdout)

    def test_time_formats_for_departure(self):
        for depart in ("8:00", "08:00", "08:00:00"):
            result = S.run_cli_text(ONE, "A", "B", depart)
            self.assert_served(result, "Arrive B at 08:10")

    def test_arrival_departure_form_with_wait(self):
        result = S.run_cli_text(WAIT, "A", "B", "07:59")
        self.assert_served(result, "Arrive B at 08:10")
        plain = S.run_cli_text(ONE, "A", "B", "07:59")
        self.assert_served(plain, "Arrive B at 08:10")

    def test_several_trips_sharing_a_route_name(self):
        result = S.run_cli_text(SHARED, "A", "C", "07:00")
        self.assert_served(result, "Arrive C at 08:40")
        self.assertIn("Change at B", result.stdout)

    def test_hours_past_24(self):
        result = S.run_cli_text(OVERNIGHT, "A", "B", "24:30")
        self.assert_served(result, "Arrive B at 25:30")
        self.assertIn("25:10", result.stdout)


if __name__ == "__main__":
    unittest.main()
