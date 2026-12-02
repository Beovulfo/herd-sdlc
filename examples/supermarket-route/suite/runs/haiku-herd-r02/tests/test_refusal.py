import random
import unittest

from routeopt.api import solve
from routeopt.model import RouteError


def _random_store(rng):
    """A small random grid with S, E and 1 to 3 requested products (own text builder)."""
    w, h = rng.randint(3, 9), rng.randint(3, 6)
    grid = [["#" if rng.random() < 0.35 else "." for _ in range(w)] for _ in range(h)]
    cells = [(r, c) for r in range(h) for c in range(w)]
    start, end = rng.sample(cells, 2)
    grid[start[0]][start[1]] = "S"
    grid[end[0]][end[1]] = "E"
    free = [x for x in cells if x not in (start, end)]
    spots = rng.sample(free, rng.randint(1, min(3, len(free))))
    rows = ["".join(line) for line in grid]
    lines = ["MAP", *rows, "PRODUCTS"]
    lines += [f"{i + 1}:item{i + 1}:{r}:{c}" for i, (r, c) in enumerate(spots)]
    lines.append("LIST")
    lines += [f"{i + 1}:item{i + 1}" for i in range(len(spots))]
    return "\n".join(lines) + "\n", rows, start, end, spots


def _reachable(rows, start):
    """Plain flood fill from S over non-wall cells (own code)."""
    h, w = len(rows), len(rows[0])
    seen, stack = {start}, [start]
    while stack:
        r, c = stack.pop()
        for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            if 0 <= nr < h and 0 <= nc < w and rows[nr][nc] != "#" and (nr, nc) not in seen:
                seen.add((nr, nc))
                stack.append((nr, nc))
    return seen


def _should_refuse(rows, start, end, spots):
    reach = _reachable(rows, start)
    if end not in reach:
        return True
    for r, c in spots:
        if rows[r][c] != "#":
            if (r, c) not in reach:
                return True
        else:
            beside = [(r + dr, c + dc) for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1))
                      if 0 <= r + dr < len(rows) and 0 <= c + dc < len(rows[0])
                      and rows[r + dr][c + dc] != "#"]
            if not any(b in reach for b in beside):
                return True
    return False


class RefusalTest(unittest.TestCase):
    def test_refused_exactly_when_plain_search_says_unreachable(self):
        rng = random.Random(7)
        refused = served = 0
        for _ in range(400):
            text, rows, start, end, spots = _random_store(rng)
            expect = _should_refuse(rows, start, end, spots)
            try:
                solve(text)
                got = False
            except RouteError as err:
                got = True
                self.assertTrue(str(err), "a refusal needs a message")
            self.assertEqual(got, expect, text)
            refused += got
            served += not got
        self.assertGreater(refused, 0)
        self.assertGreater(served, 0)


if __name__ == "__main__":
    unittest.main()
