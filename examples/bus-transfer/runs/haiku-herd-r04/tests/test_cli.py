import unittest

from tests.support import run_cli, write_temp

HAND_CASE = """# four stops, three routes
stop A Central
stop B Market
stop C Hill
stop D Airport
route R1
trip T1 A 08:00 B 08:10 C 08:20
route R2
trip T0 B 08:12 D 08:20
trip T2 B 08:13 D 08:30
route R3
trip T9 A 08:05 D 09:00
"""


class CliTests(unittest.TestCase):
    def test_documented_format(self):
        path = write_temp(HAND_CASE)
        result = run_cli([path, "A", "D", "08:00"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout,
            "arrive 08:30\nride R1 T1 A 08:00 -> B 08:10\nchange at B\nride R2 T2 B 08:13 -> D 08:30\n",
        )

    def test_names_work_as_well_as_ids(self):
        path = write_temp(HAND_CASE)
        result = run_cli([path, "Central", "Airport", "08:00"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("arrive 08:30\n"))

    def test_same_start_and_destination(self):
        path = write_temp(HAND_CASE)
        result = run_cli([path, "A", "A", "08:00"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "arrive 08:00\n")

    def test_min_transfer_option(self):
        path = write_temp(HAND_CASE)
        result = run_cli([path, "A", "D", "08:00", "--min-transfer", "4"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "arrive 09:00\nride R3 T9 A 08:05 -> D 09:00\n")

    def test_seconds_shown_when_not_zero(self):
        text = "stop A\nstop B\nroute R\ntrip T1 A 08:00:30 B 08:10:45\n"
        result = run_cli([write_temp(text), "A", "B", "8:00"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "arrive 08:10:45\nride R T1 A 08:00:30 -> B 08:10:45\n")


if __name__ == "__main__":
    unittest.main()
