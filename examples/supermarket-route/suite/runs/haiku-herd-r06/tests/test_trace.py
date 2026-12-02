"""C6: with --trace, one step is one line: a one-cell move (1 s, 1 distance) or a
pick (1 s, 0 distance), each with running time and distance, on every generated store."""
import random
import unittest

from tests import gen


class TraceFormatTest(unittest.TestCase):
    def test_every_step_line_is_a_move_or_a_pick_with_running_totals(self):
        rng = random.Random(9)
        for kind, h, w in (("open", 10, 12), ("aisles", 21, 21), ("random", 18, 18)):
            rows, products = gen.random_store(rng, kind, h, w, 9)
            requested = [pid for pid, _, _ in products]
            code, out, err, _ = gen.run_cli(gen.save(gen.store_text(rows, products, requested)), "--trace")
            self.assertEqual(code, 0, err)
            steps = gen.parse_trace(out)  # raises on any line that is not the step format
            for route in ("list-order", "optimized"):
                mine = [s for s in steps if s["route"] == route]
                self.assertEqual(len(mine), len(requested) + sum(1 for s in mine if s["kind"] == "move"))
                pos = gen.start_of(rows)
                moved = 0
                for expected_step, s in enumerate(mine, start=1):
                    self.assertEqual(s["step"], expected_step, "steps are numbered 1, 2, 3 ...")
                    self.assertEqual(s["time"], expected_step, "one second per step")
                    if s["kind"] == "move":
                        moved += 1
                        self.assertEqual(abs(s["r"] - pos[0]) + abs(s["c"] - pos[1]), 1, "one-cell move")
                        pos = (s["r"], s["c"])
                    else:
                        self.assertEqual((s["r"], s["c"]), pos, "a pick happens where the walker stands")
                    self.assertEqual(s["distance"], moved, "distance counts moves only")

    def test_corner_example_trace_lines_have_exact_format(self):
        text = "MAP\nS..\n...\n...\nPRODUCTS\n101:bread@0,2\nLIST\n101:bread\n"
        code, out, err, _ = gen.run_cli(gen.save(text), "--trace")
        self.assertEqual(code, 0, err)
        self.assertIn("[list-order] step 1 move to (0,1) time=1 distance=1", out.splitlines())
        self.assertIn("[optimized] step 3 pick 101:bread at (0,2) time=3 distance=2", out.splitlines())


if __name__ == "__main__":
    unittest.main()
