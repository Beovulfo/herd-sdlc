"""Refusal: an input is refused exactly when a requested product cannot be reached,
confirmed by a separate flood fill that calls no project code."""

import random
import unittest
from collections import deque

from routeopt.store import InputError, parse_items, parse_map


def flood_reachable(rows, start, cell):
    """Plain 4-neighbour flood fill from start. Returns True if cell is walkable and reached,
    or is a blocked cell with a reached walkable neighbour (shelf picked from the aisle)."""
    h, w = len(rows), len(rows[0])
    seen = {start}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h and rows[ny][nx] == "." and (nx, ny) not in seen:
                seen.add((nx, ny))
                queue.append((nx, ny))
    x, y = cell
    if rows[y][x] == ".":
        return cell in seen
    return any((x + dx, y + dy) in seen for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0))
               if 0 <= x + dx < w and 0 <= y + dy < h)


class RefusalTest(unittest.TestCase):
    def test_refusal_matches_flood_fill(self):
        for trial in range(300):
            rng = random.Random(trial)
            w, h = rng.randint(2, 9), rng.randint(2, 9)
            rows = ["".join("#" if rng.random() < 0.35 else "." for _ in range(w)) for _ in range(h)]
            rows_list = [list(r) for r in rows]
            rows_list[0][0] = "."  # start is walkable
            rows = ["".join(r) for r in rows_list]
            n = rng.randint(1, 5)
            products = []
            for k in range(n):
                products.append({"id": str(k + 1), "name": f"p{k + 1}",
                                 "x": rng.randrange(w), "y": rng.randrange(h)})
            requested = rng.sample([str(k + 1) for k in range(n)], rng.randint(1, n))
            expected_ok = all(
                flood_reachable(rows, (0, 0), (p["x"], p["y"]))
                for p in products if p["id"] in requested)
            data = {"grid": rows, "start": [0, 0], "products": products}
            text = ",".join(requested)
            try:
                store = parse_map(data)
                parse_items(text, store)
                actual_ok = True
            except InputError:
                actual_ok = False
            self.assertEqual(actual_ok, expected_ok, f"trial {trial}: rows={rows} products={products} req={requested}")


if __name__ == "__main__":
    unittest.main()
