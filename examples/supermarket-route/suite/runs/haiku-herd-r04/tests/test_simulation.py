"""C2 and C6: step-by-step simulation with live KPIs and one JSON line per step."""

import os
import re
import tempfile
import unittest

from tests.support import FIXTURES, events_of, run_cli

TINY_LIST = "B7:bread\nA1:apple\nC3:cheese\n"


class Simulation(unittest.TestCase):
    def setUp(self):
        fd, self.list_path = tempfile.mkstemp(suffix=".list")
        with os.fdopen(fd, "w") as f:
            f.write(TINY_LIST)
        self.map_path = os.path.join(FIXTURES, "tiny.map")

    def tearDown(self):
        os.remove(self.list_path)

    def test_one_json_line_per_step_per_route(self):
        res = run_cli(self.map_path, self.list_path)
        self.assertEqual(res.returncode, 0, res.stderr)
        steps, summary = events_of(res.stdout)
        for route, expected_moves in (("list-order", 14), ("optimized", 10)):
            mine = [e for e in steps if e["route"] == route]
            moves = [e for e in mine if e["event"] == "move"]
            picks = [e for e in mine if e["event"] == "pick"]
            self.assertEqual(len(moves), expected_moves)
            self.assertEqual(len(picks), 3)
            self.assertEqual(len(mine), len(moves) + len(picks) + 2)
            self.assertEqual(mine[0]["event"], "start")
            self.assertEqual(mine[-1]["event"], "end")

    def test_running_kpis_never_decrease(self):
        res = run_cli(self.map_path, self.list_path)
        steps, _ = events_of(res.stdout)
        for route in ("list-order", "optimized"):
            mine = [e for e in steps if e["route"] == route]
            for a, b in zip(mine, mine[1:]):
                self.assertGreaterEqual(b["distance"], a["distance"])
                self.assertGreaterEqual(b["time_s"], a["time_s"])

    def test_summary_format(self):
        res = run_cli(self.map_path, self.list_path, "--summary")
        self.assertEqual(res.returncode, 0, res.stderr)
        lines = res.stdout.strip().split("\n")
        self.assertRegex(lines[0], r"^list-order: distance=\d+ time=\d+\.\d$")
        self.assertRegex(lines[1], r"^optimized: distance=\d+ time=\d+\.\d$")
        self.assertRegex(lines[2], r"^saving: \d+\.\d%$")
        self.assertEqual(len(lines), 3)


if __name__ == "__main__":
    unittest.main()
