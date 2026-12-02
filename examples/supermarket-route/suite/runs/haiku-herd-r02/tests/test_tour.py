import unittest

from routeopt.api import solve
from routeopt.generate import generate

from tests.support import CORRIDOR, check_tour


class TourTest(unittest.TestCase):
    def test_tour_visits_each_product_once_from_s_to_e(self):
        for seed in range(6):
            text = generate("islands", seed, 30, 20, n=25, list_size=8)
            check_tour(self, text, solve(text))

    def test_empty_list_walks_straight_to_checkout(self):
        text = CORRIDOR.split("LIST")[0] + "LIST\n"
        sol = solve(text)
        self.assertEqual(sol.order, ())
        self.assertEqual(sol.optimized.distance, 6)
        self.assertEqual(sol.optimized.time, 6)
        self.assertEqual(sol.time_saving, 0.0)


if __name__ == "__main__":
    unittest.main()
