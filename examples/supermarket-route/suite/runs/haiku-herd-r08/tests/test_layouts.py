"""C1: works in any supermarket, whatever its layout, including very big ones."""

import time
import unittest

from .support import check_trace, kpi_values, make_scenario, run_cli, write_file

FAMILIES = ["open", "aisles", "serpentine", "random", "pockets", "strip", "single"]


class LayoutTests(unittest.TestCase):
    def test_every_family_gives_a_valid_route_and_no_worse_than_list_order(self):
        for family in FAMILIES:
            for seed in range(3):
                with self.subTest(family=family, seed=seed):
                    text = make_scenario(family, seed, 12, 15, 8)
                    path = write_file(text)
                    run = run_cli(path)
                    self.assertEqual(run.returncode, 0, run.stderr)
                    problems, _ = check_trace(text, run.stdout)
                    self.assertEqual(problems, [])
                    compare = run_cli(path, "--compare")
                    self.assertEqual(compare.returncode, 0, compare.stderr)
                    kpis = kpi_values(compare.stdout)
                    self.assertLessEqual(kpis["optimized"][1], kpis["list-order"][1])

    def test_300_by_300_store_with_60_products_within_30_seconds(self):
        text = make_scenario("random", 7, 300, 300, 60, shelves=False)
        path = write_file(text)
        started = time.perf_counter()
        run = run_cli(path)
        elapsed = time.perf_counter() - started
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertLess(elapsed, 30.0, f"took {elapsed:.1f} s")
        problems, totals = check_trace(text, run.stdout)
        self.assertEqual(problems, [])
        self.assertGreaterEqual(totals["picks"], 2)


if __name__ == "__main__":
    unittest.main()
