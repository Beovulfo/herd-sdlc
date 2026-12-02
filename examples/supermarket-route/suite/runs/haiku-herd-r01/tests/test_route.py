"""C2: finds the best route for the picker: every product picked, valid moves, and the
optimum on small inputs checked against exhaustive search."""
import random
import tempfile
import unittest

from tests.support import (access_cells, brute_optimum, check_trace, make_grid, parse_compare,
                           parse_trace, pick_start, place_products, run_cli, write_list, write_map)


class RouteTests(unittest.TestCase):
    def test_optimum_matches_brute_force_on_walkable_products(self):
        rng = random.Random(10)
        for trial in range(25):
            family = rng.choice(["open", "maze", "random", "aisles"])
            rows, cols = 2 * rng.randint(3, 6) + 1, 2 * rng.randint(3, 6) + 1
            grid = make_grid(rng, family, rows, cols)
            start = pick_start(rng, grid)
            products = place_products(rng, grid, start, rng.randint(1, 7), shelves=False)
            if not products:
                continue
            access = [access_cells(grid, pos) for _, _, pos in products]
            expected = brute_optimum(grid, start, access)
            with tempfile.TemporaryDirectory() as folder:
                m = write_map(folder, grid, start, products)
                lst = write_list(folder, [(i, n) for i, n, _ in products])
                done = run_cli("compare", "--map", m, "--list", lst)
                self.assertEqual(done.returncode, 0, done.stderr)
                got = parse_compare(done.stdout)["opt_distance"]
                self.assertEqual(got, expected, f"trial {trial} {family}")

    def test_optimum_matches_brute_force_with_shelf_products(self):
        rng = random.Random(11)
        for trial in range(15):
            grid = make_grid(rng, "aisles", 7, 13)
            start = (3, 1)
            products = place_products(rng, grid, start, rng.randint(1, 3), shelves=True)
            if not products:
                continue
            access = [access_cells(grid, pos) for _, _, pos in products]
            expected = brute_optimum(grid, start, access)
            with tempfile.TemporaryDirectory() as folder:
                m = write_map(folder, grid, start, products)
                lst = write_list(folder, [(i, n) for i, n, _ in products])
                done = run_cli("compare", "--map", m, "--list", lst)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(parse_compare(done.stdout)["opt_distance"], expected, f"trial {trial}")

    def test_every_product_picked_and_moves_valid_on_larger_lists(self):
        rng = random.Random(12)
        grid = make_grid(rng, "aisles", 41, 41)
        start = (20, 1)
        products = place_products(rng, grid, start, 15, shelves=True)
        with tempfile.TemporaryDirectory() as folder:
            m = write_map(folder, grid, start, products)
            lst = write_list(folder, [(i, n) for i, n, _ in products])
            out = run_cli("simulate", "--map", m, "--list", lst, "--strategy", "optimized")
            self.assertEqual(out.returncode, 0, out.stderr)
            steps, kpi = parse_trace(out.stdout)
            moves = check_trace(grid, start, steps, [i for i, _, _ in products])
            self.assertEqual(kpi[1], moves)


if __name__ == "__main__":
    unittest.main()
