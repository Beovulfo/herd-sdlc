"""Attack refusal: the program refuses a requested product exactly when a plain flood fill says
no walkable path from start reaches it, and serves everything else."""
import random
import tempfile
import unittest

from tests.support import (access_cells, flood, make_grid, pick_start, place_products, run_cli,
                           write_list, write_map)


class RefusalTests(unittest.TestCase):
    def test_refusals_match_plain_flood_fill(self):
        rng = random.Random(51)
        refused = served = 0
        for trial in range(40):
            family = rng.choice(["random", "open", "maze", "disconnected"])
            rows, cols = 2 * rng.randint(3, 7) + 1, 2 * rng.randint(3, 7) + 1
            grid = make_grid(rng, family, rows, cols)
            start = pick_start(rng, grid)
            reach = flood(grid, start)
            walkable_cells = [(r, c) for r, row in enumerate(grid) for c, ch in enumerate(row)
                              if ch == "." and (r, c) != start]
            if not walkable_cells:
                continue
            count = rng.randint(1, 4)
            products = [(f"P{k}", f"item{k}", rng.choice(walkable_cells)) for k in range(count)]
            # the expected answer, by flood fill alone
            expect_refusal = any(not (set(access_cells(grid, pos)) & reach) for _, _, pos in products)
            with tempfile.TemporaryDirectory() as folder:
                m = write_map(folder, grid, start, products)
                lst = write_list(folder, [(i, n) for i, n, _ in products])
                done = run_cli("compare", "--map", m, "--list", lst)
                self.assertNotIn("Traceback", done.stderr, f"trial {trial}")
                if expect_refusal:
                    refused += 1
                    self.assertEqual(done.returncode, 2, f"trial {trial}: {done.stdout}")
                    self.assertTrue(done.stderr.strip(), f"trial {trial}")
                else:
                    served += 1
                    self.assertEqual(done.returncode, 0, f"trial {trial}: {done.stderr}")
        self.assertGreater(refused, 0)
        self.assertGreater(served, 0)


if __name__ == "__main__":
    unittest.main()
