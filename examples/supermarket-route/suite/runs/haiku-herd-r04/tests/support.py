"""Helpers for the tests. The grid reader and BFS here are separate from routeopt on purpose."""

import json
import os
import random
import subprocess
import sys
from collections import deque

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")


def run_cli(*args, timeout=120):
    return subprocess.run([sys.executable, "-m", "routeopt", *args], cwd=ROOT,
                          capture_output=True, text=True, timeout=timeout)


def parse_grid(map_text):
    """Own reader of a map: returns (walk, rows, cols, start, products{pid: (name, row, col)})."""
    lines = [l.rstrip() for l in map_text.replace("\r\n", "\n").split("\n")]
    k = [l.strip() for l in lines].index("---")
    grid = [l for l in lines[:k] if l.strip() != ""]
    rows, cols = len(grid), len(grid[0])
    walk = {}
    start = None
    for r, line in enumerate(grid):
        for c, ch in enumerate(line):
            walk[(r, c)] = ch != "#"
            if ch == "S":
                start = (r, c)
    products = {}
    for raw in lines[k + 1:]:
        if raw.strip():
            pid, name, coords = raw.strip().split(":")
            r, c = coords.split(",")
            products[pid] = (name, int(r), int(c))
    return walk, rows, cols, start, products


def flood(walk, src):
    """Own BFS over walkable cells: returns {cell: steps}."""
    seen = {src: 0}
    queue = deque([src])
    while queue:
        r, c = queue.popleft()
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nb = (r + dr, c + dc)
            if walk.get(nb) and nb not in seen:
                seen[nb] = seen[(r, c)] + 1
                queue.append(nb)
    return seen


def access_options(walk, cell):
    """Cells a picker may stand on to take the product at `cell` (own rule: own cell if walkable,
    else walkable neighbours up, down, left, right)."""
    if walk.get(cell):
        return [cell]
    r, c = cell
    opts = [(r + dr, c + dc) for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1))]
    return [o for o in opts if walk.get(o)]


def events_of(stdout):
    """Split CLI stdout into JSON step events and plain summary lines."""
    steps, summary = [], []
    for line in stdout.splitlines():
        if line.startswith("{"):
            steps.append(json.loads(line))
        elif line.strip():
            summary.append(line)
    return steps, summary


def random_map(rng, rows, cols, wall_share, products, requested, floor_share=0.0):
    """Random map text plus a list. Requested products are chosen among those a picker can reach,
    so the answer exists. Returns (map_text, list_text, requested_pids)."""
    grid = [["#" if rng.random() < wall_share else "." for _ in range(cols)] for _ in range(rows)]
    sr, sc = rng.randrange(rows), rng.randrange(cols)
    grid[sr][sc] = "S"
    text_grid = ["".join(row) for row in grid]
    walk = {(r, c): grid[r][c] != "#" for r in range(rows) for c in range(cols)}
    reach = flood(walk, (sr, sc))
    cells = [(r, c) for r in range(rows) for c in range(cols) if grid[r][c] == "#" or grid[r][c] == "."]
    items = []
    for i in range(products):
        r, c = rng.choice(cells)
        items.append((f"Q{i:03d}", f"thing{i:03d}", r, c))
    prod_lines = [f"{pid}:{name}:{r},{c}" for pid, name, r, c in items]
    ok = []
    for pid, name, r, c in items:
        if any(o in reach for o in access_options(walk, (r, c))):
            ok.append((pid, name))
    chosen = rng.sample(ok, min(requested, len(ok)))
    map_text = "\n".join(text_grid) + "\n---\n" + "\n".join(prod_lines) + "\n"
    list_text = "\n".join(f"{pid}:{name}" for pid, name in chosen) + "\n"
    return map_text, list_text, [pid for pid, _ in chosen]
