"""C5: the CLI prints one line per leg and exits 0; no journey prints 'no journey' and exits 2."""

import os
import unittest
from pathlib import Path

from tests.helpers import ROOT, run_cli

TWO_BUS = ROOT / "tests" / "data" / "two-bus.json"
EXPECTED = [
    "R1/T1 A 08:05 -> B 08:20",
    "change at B",
    "R2/T3 B 08:25 -> C 08:50",
    "arrive C 08:50",
]


class TestCli(unittest.TestCase):
    def test_two_bus_journey_text(self):
        result = run_cli(TWO_BUS, "A", "C", "08:00")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), EXPECTED)

    def test_one_line_per_leg(self):
        result = run_cli(TWO_BUS, "A", "C", "08:00")
        leg_lines = [line for line in result.stdout.splitlines() if " -> " in line]
        self.assertEqual(len(leg_lines), 2)

    def test_names_and_time_forms_give_the_same_output(self):
        for origin, dest, when in [("Alpha", "Charlie", "8:00"),
                                   ("A", "C", "08:00:00")]:
            result = run_cli(TWO_BUS, origin, dest, when)
            self.assertEqual(result.stdout.splitlines(), EXPECTED, (origin, when))

    def test_json_output(self):
        import json
        result = run_cli(TWO_BUS, "A", "C", "08:00", "--json")
        data = json.loads(result.stdout)
        self.assertTrue(data["found"])
        self.assertEqual(data["arrival"], "08:50")
        self.assertEqual(data["changes"], ["B"])
        self.assertEqual([leg["trip"] for leg in data["legs"]], ["T1", "T3"])

    def test_impossible_prints_no_journey_and_exits_two(self):
        result = run_cli(TWO_BUS, "B", "A", "08:00")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout.splitlines()[0], "no journey")

    def test_same_stop_arrives_at_once(self):
        result = run_cli(TWO_BUS, "A", "A", "08:00")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "arrive A 08:00")


if __name__ == "__main__":
    unittest.main()
