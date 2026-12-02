"""Shared helpers for the tests: CLI runner, map/list writers, layout generators,
and independent checkers (plain BFS, brute force, trace parser).

Nothing here imports routeopt: the checks must not share code with the program."""
import json
import os
import random
import re
import subprocess
import sys
from collections import deque
from itertools import permutations
from itertools import product as cartesian

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEIGH = ((1, 0), (-1, 0), (0, 1), (0, -1))
INF = float("inf")


def run_cli(*args, timeout=120):
    return subprocess.run(
        [sys.executable, "-m", "routeopt", *args],
        cwd=ROOT, capture_output=True, text=True, timeout=timeout,
    )


def write_text(folder, name, text):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def write_map(folder, grid, start, products, name="map.json"):
    """products: list of (id, name, (row, col))."""
    data = {
        "grid": list(grid),
        "start": list(start),
        "products": [{"id": i, "name": n, "pos": list(p)} for i, n, p in products],
    }
    return write_text(folder, name, json.dumps(data))


def write_list(folder, entries, name="list.txt", sep="\n"):
    """entries: list of (id, name_or_None)."""
    return write_text(folder, name, sep.join(f"{i}:{n}" if n is not None else i for i, n in entries))


def walkable(grid, r, c):
    return 0 <= r < len(grid) and 0 <= c < len(grid[0]) and grid[r][c] == "."


def flood(grid, start):
    seen = {start}
    queue = deque([start])
    while queue:
        r, c = queue.popleft()
        for dr, dc in NEIGH:
            cell = (r + dr, c + dc)
            if walkable(grid, *cell) and cell not in seen:
                seen.add(cell)
                queue.append(cell)
    return seen


def bfs_all(grid, src):
    dist = {src: 0}
    queue = deque([src])
    while queue:
        r, c = queue.popleft()
        for dr, dc in NEIGH:
            cell = (r + dr, c + dc)
            if walkable(grid, *cell) and cell not in dist:
                dist[cell] = dist[(r, c)] + 1
                queue.append(cell)
    return dist


def access_cells(grid, pos):
    r, c = pos
    if walkable(grid, r, c):
        return [pos]
    return [(r + dr, c + dc) for dr, dc in NEIGH if walkable(grid, r + dr, c + dc)]


def brute_optimum(grid, start, access_lists):
    """Smallest walk start -> one access cell per item (any order) -> start.
    Exhaustive over every order and every access choice. Only for tiny inputs."""
    cache = {}

    def d(a, b):
        if a not in cache:
            cache[a] = bfs_all(grid, a)
        return cache[a].get(b, INF)

    best = INF
    for order in permutations(range(len(access_lists))):
        for combo in cartesian(*[access_lists[i] for i in order]):
            cost = d(start, combo[0]) + d(combo[-1], start)
            cost += sum(d(combo[i], combo[i + 1]) for i in range(len(combo) - 1))
            best = min(best, cost)
    return best


def make_grid(rng, family, rows, cols):
    """Layout families. Returns a list of strings. Rows and cols should be odd for maze."""
    if family == "line":
        return ["." * cols]
    if family == "open":
        cells = [["."] * cols for _ in range(rows)]
    elif family == "aisles":
        cells = [["."] * cols for _ in range(rows)]
        for c in range(1, cols - 1):
            if c % 3 == 0:
                for r in range(1, rows - 1):
                    cells[r][c] = "#"
    elif family == "random":
        cells = [["#" if rng.random() < 0.25 else "." for _ in range(cols)] for _ in range(rows)]
    elif family == "maze":
        cells = [["#"] * cols for _ in range(rows)]
        cells[1][1] = "."
        stack = [(1, 1)]
        while stack:
            r, c = stack[-1]
            options = []
            for dr, dc in ((2, 0), (-2, 0), (0, 2), (0, -2)):
                nr, nc = r + dr, c + dc
                if 1 <= nr <= rows - 2 and 1 <= nc <= cols - 2 and cells[nr][nc] == "#":
                    options.append((dr, dc))
            if not options:
                stack.pop()
                continue
            dr, dc = rng.choice(options)
            cells[r + dr // 2][c + dc // 2] = "."
            cells[r + dr][c + dc] = "."
            stack.append((r + dr, c + dc))
    elif family == "disconnected":
        cells = [["."] * cols for _ in range(rows)]
        for r in range(rows):
            cells[r][cols // 2] = "#"
    else:
        raise ValueError(family)
    return ["".join(row) for row in cells]


def pick_start(rng, grid):
    cells = [(r, c) for r, row in enumerate(grid) for c, ch in enumerate(row) if ch == "."]
    return rng.choice(cells)


def place_products(rng, grid, start, count, shelves=False, reachable=True):
    """Random products (id, name, pos). Walkable products sit on '.' cells; shelf products
    sit on '#' cells next to a walkable cell. reachable=True keeps them in the start's component."""
    reach = flood(grid, start)
    walk_cands = [cell for cell in reach if cell != start]
    shelf_cands = []
    if shelves:
        for r, row in enumerate(grid):
            for c, ch in enumerate(row):
                if ch == "#" and any(walkable(grid, r + dr, c + dc) and (r + dr, c + dc) in reach
                                     for dr, dc in NEIGH):
                    shelf_cands.append((r, c))
    pool = walk_cands + shelf_cands
    if not reachable:
        pool = [(r, c) for r, row in enumerate(grid) for c, ch in enumerate(row) if ch == "."]
    rng.shuffle(pool)
    chosen = pool[:count]
    return [(f"P{k:03d}", f"item{k:03d}", pos) for k, pos in enumerate(chosen)]


def parse_trace(stdout):
    """Parse simulate output. Returns (steps, kpi) where steps is a list of dicts."""
    move_re = re.compile(r"^step (\d+): move to \((\d+),(\d+)\) time=(\d+) distance=(\d+)$")
    pick_re = re.compile(r"^step (\d+): pick (\S+) (.+?) at \((\d+),(\d+)\) time=(\d+) distance=(\d+)$")
    kpi_re = re.compile(r"^KPI time_to_prepare_basket=(\d+) distance_covered=(\d+)$")
    steps, kpi = [], None
    for line in stdout.splitlines():
        m = move_re.match(line)
        if m:
            n, r, c, t, d = map(int, m.groups())
            steps.append({"n": n, "kind": "move", "cell": (r, c), "time": t, "distance": d, "line": line})
            continue
        m = pick_re.match(line)
        if m:
            n, pid, name, r, c, t, d = m.groups()
            steps.append({"n": int(n), "kind": "pick", "id": pid, "name": name, "cell": (int(r), int(c)),
                          "time": int(t), "distance": int(d), "line": line})
            continue
        m = kpi_re.match(line)
        if m:
            kpi = (int(m.group(1)), int(m.group(2)))
    return steps, kpi


def parse_compare(stdout):
    """Returns dict with optimized and list-order distance/time and saving."""
    lines = stdout.strip().splitlines()
    opt = list(map(int, re.findall(r"\d+", lines[0])))
    lst = list(map(int, re.findall(r"\d+", lines[1])))
    saving = float(re.search(r"saving=([\d.]+)%", lines[2]).group(1))
    return {"opt_distance": opt[0], "opt_time": opt[1], "list_distance": lst[0],
            "list_time": lst[1], "saving": saving}


def check_trace(grid, start, steps, expected_picks):
    """Walk the trace with independent code. Each move must go to a walkable neighbour; each
    pick must happen on the walker's cell, and every expected product must be picked once.
    Returns the number of moves."""
    pos = start
    moves = 0
    picked = []
    for step in steps:
        if step["kind"] == "move":
            r, c = step["cell"]
            assert abs(r - pos[0]) + abs(c - pos[1]) == 1, f"move not to a neighbour: {step['line']}"
            assert walkable(grid, r, c), f"move onto a blocked cell: {step['line']}"
            pos = step["cell"]
            moves += 1
        else:
            assert step["cell"] == pos, f"pick away from the walker: {step['line']}"
            picked.append(step["id"])
    assert pos == start, "route does not end at the start cell"
    assert sorted(picked) == sorted(expected_picks), f"picked {picked}, expected {expected_picks}"
    return moves
