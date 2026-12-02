import time
import unittest

from routeopt.api import solve
from routeopt.generate import FAMILIES, generate

from tests.support import check_tour, distance_function, optimum, read_store, candidates

HAND_MAP = (
    "MAP\n"
    "#######\n"
    "S.#...#\n"
    "..#.#.#\n"
    "#...#.E\n"
    "#######\n"
    "PRODUCTS\n"
    "1:tea:1:1\n"
    "2:jam:2:0\n"
    "3:oil:3:3\n"
    "4:ham:1:5\n"
    "5:rice:2:6\n"
    "LIST\n"
    "5:rice, 1:tea, 4:ham, 2:jam, 3:oil\n"
)


class LayoutTest(unittest.TestCase):
    def test_hand_made_layout_matches_brute_force(self):
        sol = solve(HAND_MAP)
        check_tour(self, HAND_MAP, sol)
        rows, start, end, products, listed = read_store(HAND_MAP)
        cands = [candidates(rows, *products[p][1:]) for p in listed]
        self.assertEqual(sol.optimized.distance, optimum(distance_function(rows), start, end, cands))

    def test_every_family_gives_valid_optimal_tours_on_30_seeds(self):
        for family in FAMILIES:
            for seed in range(30):
                text = generate(family, seed, 24, 14, n=7, list_size=6)
                sol = solve(text)
                check_tour(self, text, sol)
                rows, start, end, products, listed = read_store(text)
                cands = [candidates(rows, *products[p][1:]) for p in listed]
                best = optimum(distance_function(rows), start, end, cands)
                self.assertEqual(sol.optimized.distance, best, (family, seed))

    def test_big_store_gets_valid_tour_within_time_limit(self):
        text = generate("aisles", 1, 300, 200, n=100)
        began = time.monotonic()
        sol = solve(text)
        elapsed = time.monotonic() - began
        check_tour(self, text, sol)
        self.assertLess(elapsed, 120, "a 300x200 store with 100 items took too long")

    def test_big_irregular_store_gets_valid_tour(self):
        text = generate("blobs", 2, 300, 200, n=100)
        check_tour(self, text, solve(text))


if __name__ == "__main__":
    unittest.main()
