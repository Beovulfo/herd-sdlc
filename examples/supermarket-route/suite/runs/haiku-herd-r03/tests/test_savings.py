"""C3: optimized time is more than 30% below list-order time on the benchmark."""
import unittest

from routeopt.bench import scenarios, saving_of
from routeopt.sim import simulate


class SavingsTests(unittest.TestCase):
    def test_all_benchmark_scenarios_save_over_30_percent(self):
        for name, m, lst in scenarios():
            _, summ = simulate(m, lst)
            s = saving_of(summ)
            self.assertGreater(s, 30.0, f"{name}: {summ}")

    def test_hand_case_saving(self):
        _, summ = simulate(*_hand())
        self.assertEqual(summ[2], "saving: 34.8%")


def _hand():
    from routeopt.gen import HAND_MAP, HAND_LIST
    return HAND_MAP, HAND_LIST


if __name__ == "__main__":
    unittest.main()
