"""C4 and C5: on a 200x200 benchmark store with 5 seeded 30-item lists, the optimized
route saves more than 30% of time-to-prepare-basket over the list-order route."""

import random
import sys
import unittest

from supermarket import api

from .support import find_cell, grid_scenario, kpi_values, run_cli, write_file

SIZE = 200
CATALOG = 300
LIST_LEN = 30
SEEDS = [11, 22, 33, 44, 55]


def benchmark_store():
    """Aisles of shelves every 4 columns, with S at the top-left and E at the bottom-right."""
    rows = []
    for r in range(SIZE):
        row = []
        for c in range(SIZE):
            if 1 <= r <= SIZE - 2 and c % 4 == 2:
                row.append("#")
            else:
                row.append(".")
        rows.append(row)
    rows[0][0] = "S"
    rows[SIZE - 1][SIZE - 1] = "E"
    return ["".join(row) for row in rows]


def benchmark_text(rows, seed):
    rng = random.Random(f"benchmark-{seed}")
    shelves = [(r, c) for r in range(SIZE) for c in range(SIZE) if rows[r][c] == "#"]
    spots = rng.sample(shelves, CATALOG)
    products = [(str(i + 1), f"item-{i + 1}", cell) for i, cell in enumerate(spots)]
    requested = [p[0] for p in rng.sample(products, LIST_LEN)]
    return grid_scenario(rows, products, requested)


class BenchmarkTests(unittest.TestCase):
    def test_optimized_saves_more_than_30_percent_on_each_seeded_list(self):
        rows = benchmark_store()
        for seed in SEEDS:
            with self.subTest(seed=seed):
                text = benchmark_text(rows, seed)
                optimized, listed = api.compare(text)
                saving = api.saving(listed.time, optimized.time)
                print(f"\nseed {seed}: list-order time {listed.time:g}, optimized time "
                      f"{optimized.time:g}, saving {saving:.1f}%", file=sys.stderr)
                self.assertGreater(saving, 30.0)
                self.assertLessEqual(optimized.distance, listed.distance)

    def test_command_line_compare_reports_the_saving_on_the_first_list(self):
        text = benchmark_text(benchmark_store(), SEEDS[0])
        run = run_cli(write_file(text), "--compare")
        self.assertEqual(run.returncode, 0, run.stderr)
        saving_line = run.stdout.splitlines()[-1]
        self.assertTrue(saving_line.startswith("SAVING time="), saving_line)
        percent = float(saving_line.split("time=")[1].split("%")[0])
        self.assertGreater(percent, 30.0)
        kpis = kpi_values(run.stdout)
        self.assertIn("optimized", kpis)
        self.assertIn("list-order", kpis)


if __name__ == "__main__":
    unittest.main()
