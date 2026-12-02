"""C3: the optimized route saves more than 30% of time against list order, measured on a
seeded scenario set (not assumed)."""

import unittest

from routeopt import benchmark


class BenchmarkTest(unittest.TestCase):
    def test_mean_saving_above_target(self):
        results = benchmark.run(n_scenarios=40, seed=1)
        mean = benchmark.mean_saving(results)
        self.assertGreater(mean, benchmark.TARGET_SAVING, f"mean saving {mean:.1f}%")

    def test_seeded_run_is_reproducible(self):
        a = benchmark.run(n_scenarios=8, seed=7)
        b = benchmark.run(n_scenarios=8, seed=7)
        self.assertEqual([r.saving for r in a], [r.saving for r in b])


if __name__ == "__main__":
    unittest.main()
