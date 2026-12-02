"""C1: works on any layout: five families plus seeded random layouts, larger sizes."""
import unittest

from routeopt.gen import make_map, random_list, FAMILIES
from routeopt.sim import simulate
from tests import indep
from tests.test_validity import check_route


class LayoutTests(unittest.TestCase):
    def test_every_family_and_seeded_random_layouts(self):
        sizes = [(20, 15), (45, 40), (80, 60)]
        for fam in FAMILIES:
            for w, h in sizes:
                for seed in (1, 2):
                    m, items = make_map(fam, w, h, seed=seed, n_products=12)
                    lst = random_list(items, 10, seed=seed)
                    st, summ = simulate(m, lst)
                    steps, _ = indep.parse_steps(st + summ)
                    t, d, picks = indep.recount(steps)
                    self.assertEqual(picks, 10, (fam, w, h, seed))
                    check_route(m, steps, [ln.split(":")[0] for ln in lst.splitlines() if ln])


if __name__ == "__main__":
    unittest.main()
