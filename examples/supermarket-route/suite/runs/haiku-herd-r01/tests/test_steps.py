"""C6: a step is one move to a neighbouring walkable cell or one product pick. Each step line
has running time and distance; the last step matches the route totals."""
import os
import random
import tempfile
import unittest

from tests.support import (ROOT, check_trace, make_grid, parse_trace, pick_start, place_products,
                           run_cli, write_list, write_map)

TINY = os.path.join(ROOT, "examples", "tiny_map.json")
TINY_LIST = os.path.join(ROOT, "tests", "fixtures", "tiny_list.txt")
BENCH_MAP = os.path.join(ROOT, "benchmarks", "demo_map.json")
BENCH_LIST = os.path.join(ROOT, "benchmarks", "demo_list.txt")


def check_steps(testcase, stdout, expected_moves_plus_picks, picks):
    lines = stdout.strip().splitlines()
    steps, kpi = parse_trace(stdout)
    testcase.assertIsNotNone(kpi, "no KPI line")
    testcase.assertEqual(lines[-1], f"KPI time_to_prepare_basket={kpi[0]} distance_covered={kpi[1]}")
    testcase.assertEqual(len(steps), expected_moves_plus_picks, "one line per move or pick")
    testcase.assertEqual(len(steps), len(lines) - 1, "no other lines besides steps and KPI")
    times = [s["time"] for s in steps]
    dists = [s["distance"] for s in steps]
    testcase.assertEqual(times, sorted(times))
    testcase.assertEqual(dists, sorted(dists))
    testcase.assertEqual([s["n"] for s in steps], list(range(1, len(steps) + 1)))
    testcase.assertEqual(steps[-1]["time"], kpi[0])
    testcase.assertEqual(steps[-1]["distance"], kpi[1])
    testcase.assertEqual(sum(1 for s in steps if s["kind"] == "pick"), picks)
    return steps


class StepTests(unittest.TestCase):
    def test_tiny_and_benchmark_steps_both_strategies(self):
        for strategy in ["optimized", "list-order"]:
            out = run_cli("simulate", "--map", TINY, "--list", TINY_LIST, "--strategy", strategy)
            self.assertEqual(out.returncode, 0, out.stderr)
            steps = check_steps(self, out.stdout, 10 + 3 if strategy == "list-order" else 8 + 3, 3)
            self.assertEqual(steps[-1]["distance"], 10 if strategy == "list-order" else 8)

        out = run_cli("simulate", "--map", BENCH_MAP, "--list", BENCH_LIST, "--strategy", "optimized")
        self.assertEqual(out.returncode, 0, out.stderr)
        steps, kpi = parse_trace(out.stdout)
        check_steps(self, out.stdout, kpi[1] + 25, 25)

    def test_generated_maps_steps_are_consistent_and_valid(self):
        rng = random.Random(21)
        for family in ["open", "aisles", "maze", "random"]:
            rows, cols = 2 * rng.randint(4, 8) + 1, 2 * rng.randint(4, 8) + 1
            grid = make_grid(rng, family, rows, cols)
            start = pick_start(rng, grid)
            products = place_products(rng, grid, start, rng.randint(2, 8), shelves=(family == "aisles"))
            if not products:
                continue
            with tempfile.TemporaryDirectory() as folder:
                m = write_map(folder, grid, start, products)
                lst = write_list(folder, [(i, n) for i, n, _ in products])
                for strategy in ["optimized", "list-order"]:
                    out = run_cli("simulate", "--map", m, "--list", lst, "--strategy", strategy)
                    self.assertEqual(out.returncode, 0, out.stderr)
                    steps, kpi = parse_trace(out.stdout)
                    moves = check_trace(grid, start, steps, [i for i, _, _ in products])
                    self.assertEqual(kpi[1], moves)
                    check_steps(self, out.stdout, moves + len(products), len(products))


if __name__ == "__main__":
    unittest.main()
