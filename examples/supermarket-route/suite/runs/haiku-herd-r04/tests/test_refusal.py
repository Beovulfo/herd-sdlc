"""Attack refusal: refusals are checked by a plain flood fill, and nothing servable is refused."""

import random
import unittest

from routeopt import RouteError, prepare
from tests.support import access_options, flood, parse_grid, random_map


def servable(map_text, list_text):
    """Own decision: every requested product has a walkable access cell reachable from S."""
    walk, rows, cols, start, products = parse_grid(map_text)
    reach = flood(walk, start)
    wanted = [line.split(":")[0] for line in list_text.strip().split("\n") if line.strip()]
    for pid in wanted:
        _, r, c = products[pid]
        if not any(o in reach for o in access_options(walk, (r, c))):
            return False
    return True


class Refusal(unittest.TestCase):
    def test_refuses_exactly_the_unservable_inputs(self):
        rng = random.Random(21)
        refused = served = 0
        for _ in range(300):
            m, lst, req = random_map(rng, 8, 9, rng.choice([0.1, 0.3, 0.5]), 10, rng.randint(1, 5))
            if not req:
                continue
            # Also sometimes ask for a product that a wall may hide.
            own_ok = servable(m, lst)
            try:
                prepare(m, lst)
                served += 1
                self.assertTrue(own_ok, "served an input the flood fill says cannot be reached")
            except RouteError:
                refused += 1
                self.assertFalse(own_ok, "refused an input the flood fill says can be served")
        self.assertGreater(served, 0)
        self.assertGreater(refused + served, 250)

    def test_walled_product_is_refused(self):
        m = "#S..#...#\n---\nA1:apple:0,2\nB7:bread:0,6\n"
        with self.assertRaises(RouteError):
            prepare(m, "B7:bread\n")

    def test_unrequested_walled_product_is_not_refused(self):
        m = "#S..#...#\n---\nA1:apple:0,2\nB7:bread:0,6\n"
        prepare(m, "A1:apple\n")


if __name__ == "__main__":
    unittest.main()
