"""C6: simulate prints one JSON line per step: a move to a 4-adjacent cell, a pick, or the exit."""
import json
import os
import random
import tempfile
import unittest

from tests.helpers import check_route, map_text, parse_trace, random_store, run_cli, write, find


class StepTests(unittest.TestCase):
    def test_every_line_is_a_step_and_the_trace_is_valid(self):
        for seed in range(4):
            rng = random.Random(300 + seed)
            rows, products = random_store(rng, 18, 22, 9)
            listed = [pid for pid, _, _, _ in products]
            with tempfile.TemporaryDirectory() as tmp:
                path = write(tmp, "m.txt", map_text(rows, products, listed))
                proc = run_cli("simulate", path)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            lines = proc.stdout.splitlines()
            self.assertTrue(lines)
            for line in lines:
                rec = json.loads(line)
                self.assertIn(rec["action"], ("move", "pick", "exit"))
                self.assertIn("distance_covered", rec)
                self.assertIn("time_to_prepare_basket", rec)
            check_route(rows, listed, products, parse_trace(proc.stdout))

    def test_first_move_is_next_to_start(self):
        rows = ["S...E"]
        products = [("1", "milk", 0, 2)]
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, "m.txt", map_text(rows, products, ["1"]))
            proc = run_cli("simulate", path)
        records = parse_trace(proc.stdout)
        self.assertEqual(records[0]["action"], "move")
        self.assertEqual(records[0]["cell"], [0, 1])
        self.assertEqual(records[-1]["action"], "exit")
        self.assertEqual(records[-1]["cell"], list(find(rows, "E")[0]))


if __name__ == "__main__":
    unittest.main()
