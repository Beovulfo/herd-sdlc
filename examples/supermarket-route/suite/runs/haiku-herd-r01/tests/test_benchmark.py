"""C4: the optimized route saves more than 30% time against list order on the fixed benchmark."""
import os
import unittest

from tests.support import ROOT, parse_compare, run_cli

BENCH_MAP = os.path.join(ROOT, "benchmarks", "demo_map.json")
BENCH_LIST = os.path.join(ROOT, "benchmarks", "demo_list.txt")


class BenchmarkTests(unittest.TestCase):
    def test_benchmark_files_exist_and_are_the_fixed_scenario(self):
        self.assertTrue(os.path.isfile(BENCH_MAP))
        with open(BENCH_LIST, encoding="utf-8") as handle:
            items = [line for line in handle.read().splitlines() if line.strip()]
        self.assertEqual(len(items), 25)

    def test_saving_is_more_than_30_percent(self):
        done = run_cli("compare", "--map", BENCH_MAP, "--list", BENCH_LIST)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = parse_compare(done.stdout)
        self.assertGreater(result["saving"], 30.0, done.stdout)
        recomputed = (result["list_time"] - result["opt_time"]) / result["list_time"] * 100
        self.assertAlmostEqual(recomputed, result["saving"], delta=0.06)


if __name__ == "__main__":
    unittest.main()
