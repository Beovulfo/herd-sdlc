"""C1: very big stores. 200x200 cells with 40 products must plan within 20 seconds."""
import random
import time
import unittest

from router.plan import plan_routes
from router.store import build_store

from . import support as s
from .test_layouts import _valid_route


class ScaleTests(unittest.TestCase):

    def test_200x200_aisles_40_items_under_20_seconds(self):
        text = open(s.fixture("big", "map.txt"), encoding="utf-8").read()
        lst = open(s.fixture("big", "list.txt"), encoding="utf-8").read()
        store = build_store(text, lst)
        start = time.monotonic()
        opt, base = plan_routes(store)
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, 20.0, "planning took %.1f s" % elapsed)
        rows = s.parse_rows(text)
        _valid_route(self, rows, opt, store, s.parse_products(text))
        _valid_route(self, rows, base, store, s.parse_products(text))

    def test_200x200_open_hall_40_items_under_20_seconds(self):
        rng = random.Random(11)
        grid, products = s.hall_map(200, 200, 40, rng)
        text = s.map_text(grid, products)
        lst = "\n".join(s.shuffled_list(products, 40, rng)) + "\n"
        store = build_store(text, lst)
        start = time.monotonic()
        opt, _ = plan_routes(store)
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, 20.0, "planning took %.1f s" % elapsed)
        _valid_route(self, s.parse_rows(text), opt, store, s.parse_products(text))


if __name__ == "__main__":
    unittest.main()
