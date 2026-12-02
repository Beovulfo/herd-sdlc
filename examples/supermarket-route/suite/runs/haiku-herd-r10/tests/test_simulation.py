"""C2: the simulate command prints a step-by-step record with running distance-covered and
time-to-prepare-basket, and the final values equal the summary lines."""

import re
import unittest

from tests.helpers import DATA, cli


STEP = re.compile(r"^(optimized|list-order) step=(\d+) (move|pick) .*distance=(\d+) time=(\S+)$")


class SimulationTest(unittest.TestCase):
    def test_step_records_are_cumulative_and_end_at_summary(self):
        result = cli("simulate", "--map", f"{DATA}/corridor.json", "--items", "1:milk,2:eggs")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        records = [l for l in lines if STEP.match(l)]
        self.assertTrue(records)
        last = {}
        for line in records:
            route, _, _, distance, time = STEP.match(line).groups()
            self.assertGreaterEqual(int(distance), last.get(route + "d", 0))
            self.assertGreaterEqual(float(time), last.get(route + "t", 0.0))
            last[route + "d"], last[route + "t"] = int(distance), float(time)
        self.assertEqual(last["optimized" + "d"], 4)
        self.assertEqual(last["list-order" + "d"], 6)
        self.assertIn("optimized: distance=4 time=14", lines)
        self.assertIn("list-order: distance=6 time=16", lines)
        self.assertIn("saving=12.5%", lines)


if __name__ == "__main__":
    unittest.main()
