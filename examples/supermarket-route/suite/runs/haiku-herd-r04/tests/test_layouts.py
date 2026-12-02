"""C1: valid routes on any layout: open, maze, multi-aisle, random obstacles, disconnected."""

import random
import unittest

from routeopt import prepare, route_events
from routeopt.gen import multi_aisle
from tests.support import access_options, flood, parse_grid, random_map


def check_route(testcase, map_text, list_text, requested):
    walk, rows, cols, start, products = parse_grid(map_text)
    plan = prepare(map_text, list_text)
    for which in ("list-order", "optimized"):
        events = list(route_events(plan, which))
        pos = list(events[0]["position"])
        testcase.assertEqual(tuple(pos), start)
        moves = 0
        for ev in events[1:]:
            if ev["event"] == "move":
                new = tuple(ev["position"])
                testcase.assertTrue(walk[new], "move into a wall")
                testcase.assertEqual(abs(new[0] - pos[0]) + abs(new[1] - pos[1]), 1)
                pos = list(new)
                moves += 1
            elif ev["event"] == "pick":
                testcase.assertIn(tuple(ev["position"]), set(access_options(walk, (products[ev["item"]][1], products[ev["item"]][2]))))
        testcase.assertEqual(tuple(events[-1]["position"]), start)
        testcase.assertEqual(events[-1]["distance"], moves)
        picked = [e["item"] for e in events if e["event"] == "pick"]
        testcase.assertEqual(sorted(picked), sorted(requested))


class Layouts(unittest.TestCase):
    def test_open_floor(self):
        rows, cols = 10, 12
        lines = ["." * cols for _ in range(rows)]
        lines[0] = "S" + lines[0][1:]
        items = [("A1", "apple", 3, 4), ("B7", "bread", 6, 2), ("C3", "cheese", 8, 9)]
        m = "\n".join(lines) + "\n---\n" + "\n".join(f"{p}:{n}:{r},{c}" for p, n, r, c in items) + "\n"
        check_route(self, m, "A1:apple\nB7:bread\nC3:cheese\n", ["A1", "B7", "C3"])

    def test_maze(self):
        rng = random.Random(5)
        h, w = 11, 15
        g = [["#"] * w for _ in range(h)]
        stack = [(1, 1)]
        g[1][1] = "."
        while stack:
            r, c = stack[-1]
            nbrs = [(r + dr, c + dc) for dr, dc in ((-2, 0), (2, 0), (0, -2), (0, 2))
                    if 0 < r + dr < h - 1 and 0 < c + dc < w - 1 and g[r + dr][c + dc] == "#"]
            if not nbrs:
                stack.pop()
                continue
            nr, nc = rng.choice(nbrs)
            g[r + (nr - r) // 2][c + (nc - c) // 2] = "."
            g[nr][nc] = "."
            stack.append((nr, nc))
        g[1][1] = "S"
        floor = [(r, c) for r in range(h) for c in range(w) if g[r][c] == "."]
        picks = rng.sample(floor, 6)
        items = [(f"M{i}", f"mz{i}", r, c) for i, (r, c) in enumerate(picks)]
        m = "\n".join("".join(row) for row in g) + "\n---\n" + "\n".join(f"{p}:{n}:{r},{c}" for p, n, r, c in items) + "\n"
        lst = "\n".join(f"{p}:{n}" for p, n, _, _ in items) + "\n"
        check_route(self, m, lst, [p for p, _, _, _ in items])

    def test_multi_aisle(self):
        for seed in (1, 2, 3):
            m, lst = multi_aisle(seed)
            requested = [line.split(":")[0] for line in lst.strip().split("\n")]
            check_route(self, m, lst, requested)

    def test_random_obstacles(self):
        rng = random.Random(7)
        for _ in range(5):
            m, lst, req = random_map(rng, 15, 20, 0.3, 25, 8)
            check_route(self, m, lst, req)

    def test_disconnected(self):
        # Two parts of the store, split by a wall. S is in the left part. A1 is on the right side,
        # so it is refused; here only left-side products are asked for and the route must be valid.
        m = "S..#...\n.....#.\n###.###\n---\nA1:apple:0,6\nB7:bread:0,1\n"
        lst = "B7:bread\n"
        check_route(self, m, lst, ["B7"])


if __name__ == "__main__":
    unittest.main()
