"""C4: up to 7 products, the optimized distance equals the best order found by brute force;
for any list it is never longer than the list-order route."""

import itertools
import random
import unittest

from routeopt import prepare
from routeopt.solve import tour_len
from tests.support import random_map


class Optimality(unittest.TestCase):
    def test_brute_force_matches_for_up_to_seven_products(self):
        rng = random.Random(3)
        checked = 0
        for _ in range(40):
            m, lst, req = random_map(rng, 9, 9, 0.25, 12, rng.randint(1, 7))
            if not req:
                continue
            plan = prepare(m, lst)
            n = len(plan.pids)
            best_brute = min(tour_len(plan.dist, perm)
                             for perm in itertools.permutations(range(1, n + 1)))
            self.assertEqual(tour_len(plan.dist, plan.best), best_brute)
            checked += 1
        self.assertGreaterEqual(checked, 30)

    def test_never_longer_than_list_order(self):
        rng = random.Random(9)
        for _ in range(30):
            m, lst, req = random_map(rng, 25, 25, 0.25, 40, rng.randint(8, 25))
            plan = prepare(m, lst)
            self.assertLessEqual(tour_len(plan.dist, plan.best), tour_len(plan.dist, plan.list_order))


if __name__ == "__main__":
    unittest.main()
