"""C3: simulate the picker step by step with the time and distance KPIs."""
import os
import unittest

from tests.support import ROOT, parse_compare, parse_trace, run_cli

TINY = os.path.join(ROOT, "examples", "tiny_map.json")
BENCH_MAP = os.path.join(ROOT, "benchmarks", "demo_map.json")
BENCH_LIST = os.path.join(ROOT, "benchmarks", "demo_list.txt")


class SimulateTests(unittest.TestCase):
    def test_tiny_example_step_by_step(self):
        tiny_list = os.path.join(ROOT, "tests", "fixtures", "tiny_list.txt")
        out = run_cli("simulate", "--map", TINY, "--list", tiny_list, "--strategy", "optimized")
        self.assertEqual(out.returncode, 0, out.stderr)
        steps, kpi = parse_trace(out.stdout)
        self.assertEqual(kpi, (23, 8))
        self.assertEqual(len([s for s in steps if s["kind"] == "pick"]), 3)
        self.assertEqual(out.stdout.strip().splitlines()[-1], "KPI time_to_prepare_basket=23 distance_covered=8")

    def test_kpi_line_matches_compare_on_benchmark_both_strategies(self):
        compare = parse_compare(run_cli("compare", "--map", BENCH_MAP, "--list", BENCH_LIST).stdout)
        for strategy, distance, time_ in [("optimized", compare["opt_distance"], compare["opt_time"]),
                                          ("list-order", compare["list_distance"], compare["list_time"])]:
            out = run_cli("simulate", "--map", BENCH_MAP, "--list", BENCH_LIST, "--strategy", strategy)
            self.assertEqual(out.returncode, 0, out.stderr)
            steps, kpi = parse_trace(out.stdout)
            self.assertEqual(kpi, (time_, distance), strategy)
            self.assertTrue(all("time=" in s["line"] and "distance=" in s["line"] for s in steps))
            self.assertEqual(out.stdout.strip().splitlines()[-1],
                             f"KPI time_to_prepare_basket={time_} distance_covered={distance}")


if __name__ == "__main__":
    unittest.main()
