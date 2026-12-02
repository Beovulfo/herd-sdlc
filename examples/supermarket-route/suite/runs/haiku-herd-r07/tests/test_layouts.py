"""C1: the optimizer returns valid complete routes on any layout family."""
import random
import unittest

from router.plan import plan_routes
from router.store import build_store

from . import support as s


def _valid_route(test, rows, route, store, map_products):
    """Check a route against the grid: walkable steps, every pick adjacent to its shelf, all picked once."""
    st = s.station(rows)
    width = len(rows[0])
    cur = st
    picked = []
    moves = 0
    for kind, flat, pid in route.units():
        r, c = divmod(flat, width)
        cell = (r, c)
        test.assertIn(rows[r][c], s.WALK, "step onto non-walkable cell %r" % (cell,))
        test.assertEqual(abs(cur[0] - r) + abs(cur[1] - c), 1 if kind == "move" else 0,
                         "not a single step or pick at %r" % (cell,))
        cur = cell
        if kind == "move":
            moves += 1
        else:
            name, sr, sc = map_products[pid]
            test.assertTrue(abs(sr - r) + abs(sc - c) == 1, "pick %s not beside its shelf" % pid)
            picked.append(pid)
    test.assertEqual(cur, st, "route does not end at the station")
    test.assertEqual(sorted(picked), sorted(store.requested))
    test.assertEqual(len(picked), len(set(picked)))
    return moves


class LayoutTests(unittest.TestCase):

    def _check_family(self, make, sizes, seeds):
        for seed in seeds:
            for n in sizes:
                rng = random.Random(seed * 100 + n)
                rows_n, cols_n = 17, 23
                grid, products = make(rows_n, cols_n, 30, rng)
                if len(products) < n:
                    continue
                text = s.map_text(grid, products)
                lst = s.shuffled_list(products, n, rng)
                store = build_store(text, "\n".join(lst) + "\n")
                opt, base = plan_routes(store)
                rows = s.parse_rows(text)
                pmap = s.parse_products(text)
                opt_moves = _valid_route(self, rows, opt, store, pmap)
                base_moves = _valid_route(self, rows, base, store, pmap)
                self.assertLessEqual(opt_moves, base_moves)

    def test_aisle_layouts(self):
        self._check_family(s.aisle_map, sizes=(4, 8, 12, 20), seeds=(1, 2, 3))

    def test_open_hall_layouts(self):
        self._check_family(s.hall_map, sizes=(4, 8, 12, 20), seeds=(1, 2, 3))

    def test_maze_layouts(self):
        self._check_family(lambda r, c, n, rng: s.maze_map(r, c, n, rng, density=0.3),
                           sizes=(4, 8, 12, 20), seeds=(1, 2, 3))

    def test_ring_layouts(self):
        self._check_family(s.ring_map, sizes=(4, 8, 12, 20), seeds=(1, 2))

    def test_random_dense_and_sparse_maps(self):
        for density in (0.1, 0.45):
            self._check_family(lambda r, c, n, rng, d=density: s.maze_map(r, c, n, rng, density=d),
                               sizes=(6, 14), seeds=(4, 5))


if __name__ == "__main__":
    unittest.main()
