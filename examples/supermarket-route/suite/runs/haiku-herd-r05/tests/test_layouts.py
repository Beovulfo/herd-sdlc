"""C1: valid complete routes on any layout, including a 200x200 store under a time limit."""
import random
import tempfile
import time
import unittest

from tests.helpers import check_route, map_text, parse_trace, random_store, run_cli, write

FAMILIES = ("aisles", "open", "random", "spiral")


def aisle_store(h, w, count):
    rows = []
    for r in range(h):
        row = ""
        for c in range(w):
            if r == 0 and c == 0:
                row += "S"
            elif r == h - 1 and c == w - 1:
                row += "E"
            elif 1 <= r < h - 1 and c % 4 in (1, 2) and c != w - 1:
                row += "#"
            else:
                row += "."
        rows.append(row)
    products = []
    shelves = [(r, c) for r in range(1, h - 1) for c in range(w) if rows[r][c] == "#"]
    for i, (r, c) in enumerate(shelves[:count], 1):
        products.append((str(i), f"item{i}", r, c))
    return rows, products


def spiral_store(h, w, count):
    grid = [["." for _ in range(w)] for _ in range(h)]
    for r in range(2, h - 1, 4):
        for c in range(w):
            grid[r][c] = "#"
        grid[r][w - 1 if (r // 4) % 2 == 0 else 0] = "."
    grid[0][0] = "S"
    grid[h - 1][w - 1] = "E"
    rows = ["".join(row) for row in grid]
    floor = [(r, c) for r in range(h) for c in range(w) if rows[r][c] == "."]
    products = [(str(i), f"item{i}", r, c) for i, (r, c) in enumerate(floor[3::7][:count], 1)]
    return rows, products


def disconnected_store(h, w):
    """A wall splits the store; products on the far side cannot be reached."""
    grid = [["." for _ in range(w)] for _ in range(h)]
    for r in range(h):
        grid[r][w // 2] = "#"
    grid[0][0] = "S"
    grid[h - 1][w // 2 - 1] = "E"
    rows = ["".join(row) for row in grid]
    near = [("1", "near1", 2, 1), ("2", "near2", h - 3, 2)]
    far = [("3", "far3", 1, w - 2), ("4", "far4", h - 2, w - 1)]
    return rows, near + far


class LayoutTests(unittest.TestCase):
    def _check(self, rows, products, listed):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, "map.txt", map_text(rows, products, listed))
            proc = run_cli("simulate", path)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            records = parse_trace(proc.stdout)
            by_id = {pid: (r, c) for pid, _, r, c in products}
            listed_cells = {pid: by_id[pid] for pid in listed}
            self.assertEqual(len(listed_cells), len(listed))
            moves = check_route(rows, listed, products, records)
            self.assertEqual(records[-1]["distance_covered"], moves)

    def test_random_families_give_valid_complete_routes(self):
        for kind in FAMILIES:
            for seed in range(3):
                rng = random.Random(1000 + seed)
                if kind == "aisles":
                    rows, products = aisle_store(30, 40, 12)
                elif kind == "spiral":
                    rows, products = spiral_store(40, 30, 12)
                else:
                    rows, products = random_store(rng, 25 + seed, 35, 12,
                                                  wall_rate=0.3 if kind == "random" else 0.05)
                listed = [pid for pid, _, _, _ in rng.sample(products, min(8, len(products)))]
                with self.subTest(kind=kind, seed=seed):
                    self._check(rows, products, listed)

    def test_disconnected_store_ignores_unrequested_far_products(self):
        rows, products = disconnected_store(12, 12)
        self._check(rows, products, ["1", "2"])

    def test_degenerate_two_cell_store(self):
        rows = ["SE"]
        products = [("1", "milk", 0, 1)]
        self._check(rows, products, ["1"])

    def test_large_store_under_time_limit(self):
        rng = random.Random(42)
        rows, products = random_store(rng, 200, 200, 30, wall_rate=0.15)
        listed = [pid for pid, _, _, _ in products]
        started = time.time()
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, "big.txt", map_text(rows, products, listed))
            proc = run_cli("simulate", path)
        elapsed = time.time() - started
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertLess(elapsed, 60.0, f"200x200 with 30 products took {elapsed:.1f}s")
        check_route(rows, listed, products, parse_trace(proc.stdout))


if __name__ == "__main__":
    unittest.main()
