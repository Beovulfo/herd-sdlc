"""C7: each step line has the fixed shape; summary lines follow the steps."""
import unittest

from routeopt.gen import make_map, random_list, FAMILIES, HAND_MAP, HAND_LIST
from routeopt.sim import simulate
from tests import indep


class StepFormatTests(unittest.TestCase):
    def _check(self, m, lst):
        st, summ = simulate(m, lst)
        for ln in st:
            self.assertRegex(ln, indep.STEP.pattern, ln)
        self.assertEqual([s.split(":")[0] for s in summ], ["optimized", "baseline", "saving"])
        self.assertTrue(summ[2].endswith("%"))
        steps, _ = indep.parse_steps(st)
        for s in steps:
            if s["kind"] == "pick":
                self.assertIn(s["pid"], indep.parse_map(m)[3])

    def test_hand_case(self):
        self._check(HAND_MAP, HAND_LIST)

    def test_every_family(self):
        for fam in FAMILIES:
            m, items = make_map(fam, 25, 20, seed=11, n_products=6)
            self._check(m, random_list(items, 4, seed=5))


if __name__ == "__main__":
    unittest.main()
