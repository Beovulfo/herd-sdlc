"""Attack recount: every reported number is recomputed here from the simulate trace with
separate code (plain counting), never with the program's own arithmetic."""
import os
import random
import re
import tempfile
import unittest

from tests.support import (ROOT, make_grid, parse_compare, pick_start, place_products, run_cli,
                           write_list, write_map, write_text)

TINY = os.path.join(ROOT, "examples", "tiny_map.json")
TINY_LIST = os.path.join(ROOT, "tests", "fixtures", "tiny_list.txt")
BENCH_MAP = os.path.join(ROOT, "benchmarks", "demo_map.json")
BENCH_LIST = os.path.join(ROOT, "benchmarks", "demo_list.txt")


def recount(trace_text, step_seconds=1, pick_seconds=5):
    """Count moves and picks from the printed lines; rebuild running time and distance."""
    moves = picks = 0
    last_time = last_distance = None
    for line in trace_text.splitlines():
        if line.startswith("KPI"):
            continue
        if re.search(r"\bmove to \(", line):
            moves += 1
        elif re.search(r"\bpick \S+ ", line):
            picks += 1
        else:
            raise AssertionError(f"unexpected line: {line}")
        last_time = int(re.search(r"time=(\d+)", line).group(1))
        last_distance = int(re.search(r"distance=(\d+)", line).group(1))
    expected_time = moves * step_seconds + picks * pick_seconds
    assert last_time == expected_time, (last_time, expected_time)
    assert last_distance == moves, (last_distance, moves)
    return moves, expected_time, picks


def kpi_of(trace_text):
    line = [l for l in trace_text.splitlines() if l.startswith("KPI")][-1]
    numbers = list(map(int, re.findall(r"=(\d+)", line)))
    return numbers[0], numbers[1]


class RecountTests(unittest.TestCase):
    def check_map(self, m, lst):
        compare = run_cli("compare", "--map", m, "--list", lst)
        self.assertEqual(compare.returncode, 0, compare.stderr)
        values = parse_compare(compare.stdout)
        recomputed = {}
        for strategy in ["optimized", "list-order"]:
            out = run_cli("simulate", "--map", m, "--list", lst, "--strategy", strategy)
            self.assertEqual(out.returncode, 0, out.stderr)
            moves, time_, picks = recount(out.stdout)
            self.assertEqual(kpi_of(out.stdout), (time_, moves), strategy)
            recomputed[strategy] = (moves, time_)
        self.assertEqual(recomputed["optimized"], (values["opt_distance"], values["opt_time"]))
        self.assertEqual(recomputed["list-order"], (values["list_distance"], values["list_time"]))
        saving = (recomputed["list-order"][1] - recomputed["optimized"][1]) / recomputed["list-order"][1] * 100
        self.assertAlmostEqual(saving, values["saving"], delta=0.06)

    def test_tiny_example(self):
        done = run_cli("compare", "--map", TINY, "--list", TINY_LIST)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(parse_compare(done.stdout)["opt_distance"], 8)
        self.check_map(TINY, TINY_LIST)

    def test_benchmark(self):
        self.check_map(BENCH_MAP, BENCH_LIST)

    def test_generated_maps(self):
        rng = random.Random(41)
        for family in ["open", "aisles", "maze", "random"]:
            grid = make_grid(rng, family, 2 * rng.randint(4, 8) + 1, 2 * rng.randint(4, 8) + 1)
            start = pick_start(rng, grid)
            products = place_products(rng, grid, start, rng.randint(2, 9), shelves=(family == "aisles"))
            if not products:
                continue
            with tempfile.TemporaryDirectory() as folder:
                m = write_map(folder, grid, start, products)
                lst = write_list(folder, [(i, n) for i, n, _ in products])
                self.check_map(m, lst)

    def test_collision_inputs(self):
        grid = ["#######", "#.....#", "#######"]
        with tempfile.TemporaryDirectory() as folder:
            m = write_map(folder, grid, (1, 1), [("A", "milk", (1, 2)), ("B", "milk", (1, 2)),
                                                 ("C", "milk", (1, 4))])
            lst = write_list(folder, [("A", None), ("B", None), ("C", None)])
            self.check_map(m, lst)
            dup_list = write_text(folder, "dups.txt", "A:milk\nA:milk\nC\n")
            self.check_map(m, dup_list)


if __name__ == "__main__":
    unittest.main()
