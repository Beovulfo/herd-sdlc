"""C4: the seeded benchmark saves more than 30% of time-to-prepare-basket, identically on rerun."""
import unittest

from routeopt.generate import benchmark
from tests.helpers import run_cli


class BenchmarkTests(unittest.TestCase):
    def test_saving_is_over_thirty_percent(self):
        lines, passed, saving = benchmark(7)
        self.assertTrue(passed, lines[-1])
        self.assertGreater(saving, 30.0)

    def test_rerun_is_identical(self):
        first, _, _ = benchmark(7)
        second, _, _ = benchmark(7)
        self.assertEqual(first, second)

    def test_cli_prints_pass_and_exits_zero(self):
        proc = run_cli("benchmark", "--seed", "7")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("PASS", proc.stdout)


if __name__ == "__main__":
    unittest.main()
