"""C3: the pickup order visits each product once from S to E, and for up to 8 items it
matches the brute-force minimum walking distance."""

import itertools
import random
import unittest

from supermarket import api

from .support import access_cells, find_cell, flood, grid_scenario, neighbours


def brute_minimum(rows, s, e, spots_per_product):
    """Exhaustive search over every product order and every pickup spot (independent code)."""
    cache = {}

    def dist(a, b):
        if a not in cache:
            cache[a] = flood(rows, a)
        return cache[a][b]

    best = None
    n = len(spots_per_product)
    for order in itertools.permutations(range(n)):
        for spots in itertools.product(*[spots_per_product[i] for i in order]):
            cost, here = 0, s
            for spot in spots:
                cost += dist(here, spot)
                here = spot
            cost += dist(here, e)
            if best is None or cost < best:
                best = cost
    return best


def random_grid(rng, n_rows, n_cols, wall_p):
    rows = []
    for _ in range(n_rows):
        rows.append("".join("#" if rng.random() < wall_p else "." for _ in range(n_cols)))
    cells = [(r, c) for r in range(n_rows) for c in range(n_cols)]
    s, e = rng.sample(cells, 2)
    grid = [list(row) for row in rows]
    grid[s[0]][s[1]] = "S"
    grid[e[0]][e[1]] = "E"
    return ["".join(row) for row in grid]


class OptimizerTests(unittest.TestCase):
    def test_optimized_distance_equals_brute_force_minimum_up_to_8_items(self):
        rng = random.Random("optimizer-exact")
        checked = 0
        while checked < 40:
            rows = random_grid(rng, 6, 7, 0.25)
            s, e = find_cell(rows, "S"), find_cell(rows, "E")
            reach = flood(rows, s)
            if e not in reach:
                continue
            cells = [(r, c) for r in range(6) for c in range(7) if rows[r][c] in ".#"]
            cells = [cell for cell in cells if any(a in reach for a in access_cells(rows, cell))]
            if not cells:
                continue
            k = rng.randint(1, min(8, len(cells)))
            chosen = rng.sample(cells, k)
            products = [(str(i + 1), f"item{i + 1}", cell) for i, cell in enumerate(chosen)]
            text = grid_scenario(rows, products)
            spots = [[a for a in access_cells(rows, cell) if a in reach] for _, _, cell in products]
            expected = brute_minimum(rows, s, e, spots)

            loaded = api.load(text)
            result = api.run(loaded, "optimized")
            self.assertAlmostEqual(result.distance, expected, places=9, msg=text)
            ids = [stop.product.pid for stop in result.order]
            self.assertEqual(sorted(ids), sorted(p[0] for p in products), msg=text)
            self.assertEqual(len(ids), len(set(ids)))
            checked += 1

    def test_product_on_shelf_is_picked_from_its_best_neighbour(self):
        rows = ["S#E", "..."]
        products = [("1", "milk", (0, 1))]
        result = api.plan(grid_scenario(rows, products))
        s, e = find_cell(rows, "S"), find_cell(rows, "E")
        spots = [access_cells(rows, (0, 1))]  # (0,0), (0,2) and (1,1): every walkable neighbour
        self.assertEqual(len(spots[0]), 3)
        self.assertEqual(result.distance, brute_minimum(rows, s, e, spots))
        self.assertEqual(result.distance, 4.0)

    def test_each_product_visited_exactly_once_with_more_items(self):
        rng = random.Random("optimizer-big")
        rows = random_grid(rng, 30, 30, 0.2)
        reach = flood(rows, find_cell(rows, "S"))
        cells = [cell for cell in reach if rows[cell[0]][cell[1]] == "."]
        chosen = rng.sample(cells, 20)
        products = [(str(i + 1), f"item{i + 1}", cell) for i, cell in enumerate(chosen)]
        result = api.plan(grid_scenario(rows, products))
        ids = [stop.product.pid for stop in result.order]
        self.assertEqual(sorted(ids), sorted(p[0] for p in products))


if __name__ == "__main__":
    unittest.main()
