"""Attack refusal: the program refuses exactly the requested products a plain search cannot reach."""
import random
import tempfile
import unittest

from tests.helpers import distances_from, find, map_text, pick_cell, random_store, run_cli, write


def pocket(rows, rng):
    """Wall in one interior cell that becomes a floor pocket. Returns (rows, cell) or None."""
    h, w = len(rows), len(rows[0])
    for _ in range(200):
        r, c = rng.randrange(1, h - 1), rng.randrange(1, w - 1)
        neighbours = [(r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)]
        if any(rows[y][x] in "SE" for y, x in neighbours + [(r, c)]):
            continue
        grid = [list(row) for row in rows]
        grid[r][c] = "."
        for y, x in neighbours:
            grid[y][x] = "#"
        return ["".join(row) for row in grid], (r, c)
    return None


class RefusalTests(unittest.TestCase):
    def test_refused_exactly_when_a_requested_product_is_unreachable(self):
        checked_refusals = 0
        checked_served = 0
        for seed in range(40):
            rng = random.Random(900 + seed)
            rows, products = random_store(rng, 10, 10, 5)
            made = pocket(rows, rng)
            if made is None:
                continue
            rows, cell = made
            requested = [pid for pid, _, _, _ in products]
            pocket_id = "99"
            if rng.random() < 0.5:
                requested.append(pocket_id)
            all_products = products + [(pocket_id, "pocket", cell[0], cell[1])]
            start = find(rows, "S")[0]
            reach = distances_from(rows, start)
            if find(rows, "E")[0] not in reach:
                continue
            by_id = {pid: (r, c) for pid, _, r, c in all_products}
            expect_refusal = any(pick_cell(rows, by_id[pid], reach) is None for pid in requested)
            with tempfile.TemporaryDirectory() as tmp:
                path = write(tmp, "m.txt", map_text(rows, all_products, requested))
                proc = run_cli("solve", path)
            with self.subTest(seed=seed, requested=requested):
                if expect_refusal:
                    self.assertEqual(proc.returncode, 1)
                    self.assertNotIn("Traceback", proc.stderr)
                    checked_refusals += 1
                else:
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    checked_served += 1
        self.assertGreater(checked_refusals, 0)
        self.assertGreater(checked_served, 0)


if __name__ == "__main__":
    unittest.main()
