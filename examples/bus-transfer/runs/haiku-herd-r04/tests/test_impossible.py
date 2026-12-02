import unittest

from tests.support import run_cli, write_temp

NETWORK = """stop A
stop B
stop C
route R
trip T1 A 08:00 B 08:10
"""


class ImpossibleTests(unittest.TestCase):
    def run_query(self, origin, dest, depart, *extra):
        path = write_temp(NETWORK)
        return run_cli([path, origin, dest, depart, *extra])

    def test_disconnected_stop(self):
        result = self.run_query("A", "C", "08:00")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr.strip(), "no journey possible from A to C departing 08:00")

    def test_after_the_last_bus(self):
        result = self.run_query("A", "B", "08:01")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.strip(), "no journey possible from A to B departing 08:01")
        self.assertNotIn("Traceback", result.stderr)

    def test_change_too_tight_by_one_second(self):
        text = "stop A\nstop B\nstop C\nroute R\ntrip T1 A 08:00 B 08:10:00\nroute S\ntrip T2 B 08:12:59 C 08:20\n"
        path = write_temp(text)
        result = run_cli([path, "A", "C", "08:00"])
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.strip(), "no journey possible from A to C departing 08:00")

    def test_unknown_stop_is_bad_input_not_no_journey(self):
        result = self.run_query("A", "Z", "08:00")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown stop 'Z'", result.stderr)


if __name__ == "__main__":
    unittest.main()
