import unittest

from routeopt.bench import run_benchmark
from routeopt.sim import simulate
from routeopt.bench import scenario
from routeopt.mapio import parse_list_lines, parse_map, resolve_list
from routeopt.sim import compare, saving_fraction
from tests.helpers import run_cli


class BenchmarkTests(unittest.TestCase):
    def test_scenario_set_is_fixed_and_full(self):
        res = run_benchmark()
        self.assertEqual(res["count"], 30)
        self.assertEqual(res["family_counts"], {"parallel": 10, "grid": 10, "random": 10})
        for family, mean in res["family_means"].items():
            self.assertGreater(mean, 0.30, family)
        self.assertGreater(res["overall"], 0.30)

    def test_one_saving_recomputed_from_trace(self):
        family, text, requested = scenario(12)
        store = parse_map(text)
        products = resolve_list(parse_list_lines("\n".join(requested)), store)
        planner, listed, optimized, kl, ko = compare(store, products)
        t_list = [e for e in simulate(planner, listed)][-1].t
        t_opt = [e for e in simulate(planner, optimized)][-1].t
        self.assertAlmostEqual(saving_fraction(kl, ko), (t_list - t_opt) / t_list, places=9)
        self.assertGreater((t_list - t_opt) / t_list, 0.30)

    def test_check_flag_exits_zero_when_above_30_percent(self):
        r = run_cli("benchmark", "--check")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
