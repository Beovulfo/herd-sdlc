"""Attack refusal: every refusal (unreachable requested product, unreachable checkout) is
confirmed by a separate flood fill, and nothing that could be served is refused."""

import random
import unittest

from .support import access_cells, find_cell, flood, grid_scenario, run_cli, write_file


def expected_refusal(rows, products, requested):
    s = find_cell(rows, "S")
    e = find_cell(rows, "E")
    reach = flood(rows, s)
    if e is not None and e not in reach:
        return True
    for pid in requested:
        cell = products[pid]
        if not any(a in reach for a in access_cells(rows, cell)):
            return True
    return False


class RefusalTests(unittest.TestCase):
    def test_program_refuses_exactly_what_a_flood_fill_says_is_unservable(self):
        rng = random.Random("refusal-check")
        refused = served = 0
        for case in range(60):
            n_rows, n_cols = 5, 6
            grid = [["#" if rng.random() < 0.3 else "." for _ in range(n_cols)] for _ in range(n_rows)]
            cells = [(r, c) for r in range(n_rows) for c in range(n_cols)]
            s, e = rng.sample(cells, 2)
            grid[s[0]][s[1]] = "S"
            grid[e[0]][e[1]] = "E"
            rows = ["".join(row) for row in grid]
            others = [cell for cell in cells if cell not in (s, e)]
            chosen = rng.sample(others, 3)
            products = {str(i + 1): cell for i, cell in enumerate(chosen)}
            pids = list(products)
            requested = rng.sample(pids, rng.randint(1, 2))
            text = grid_scenario(rows, [(pid, f"item{pid}", products[pid]) for pid in pids], requested)
            expected = expected_refusal(rows, products, requested)
            run = run_cli(write_file(text))
            with self.subTest(case=case, rows=rows, requested=requested):
                if expected:
                    refused += 1
                    self.assertNotEqual(run.returncode, 0, run.stdout)
                    self.assertNotIn("Traceback", run.stderr)
                    self.assertEqual(len(run.stderr.strip().splitlines()), 1)
                else:
                    served += 1
                    self.assertEqual(run.returncode, 0, run.stderr)
        self.assertGreater(refused, 0)
        self.assertGreater(served, 0)


if __name__ == "__main__":
    unittest.main()
