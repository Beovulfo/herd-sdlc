"""Test helpers. They do not import routeopt: own reader, own BFS, own route maths."""

import itertools
import os
import subprocess
import sys
import tempfile
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INF = float("inf")
PICK_SECONDS = 5

CORRIDOR = "MAP\n#######\nS.....E\n#######\nPRODUCTS\n1:milk:1:4\n2:bread:1:1\n3:eggs:1:5\nLIST\n1:milk\n2:bread\n3:eggs\n"
CORRIDOR_OUT = [
    "order: 2 1 3",
    "optimized: distance=6 time=21",
    "baseline: distance=12 time=27",
    "saving: time=22.2% distance=50.0%",
]


def read_store(text):
    """Return rows, start, end, products {pid: (name, row, col)}, listed ids in list order."""
    section, rows, products, listed = None, [], {}, []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line in ("MAP", "PRODUCTS", "LIST"):
            section = line
            continue
        if section == "MAP":
            rows.append(line)
        elif section == "PRODUCTS":
            parts = line.split(":")
            if not parts[-1].isdigit():
                continue  # header line
            products[parts[0]] = (":".join(parts[1:-2]), int(parts[-2]), int(parts[-1]))
        elif section == "LIST":
            for piece in line.split(","):
                pid = piece.split(":")[0].strip()
                if pid:
                    listed.append(pid)
    start = end = None
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            if ch == "S":
                start = (r, c)
            elif ch == "E":
                end = (r, c)
    return rows, start, end, products, listed


def bfs(rows, src):
    h, w = len(rows), len(rows[0])
    dist = {src: 0}
    queue = deque([src])
    while queue:
        r, c = queue.popleft()
        for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            if 0 <= nr < h and 0 <= nc < w and rows[nr][nc] != "#" and (nr, nc) not in dist:
                dist[(nr, nc)] = dist[(r, c)] + 1
                queue.append((nr, nc))
    return dist


def distance_function(rows):
    cache = {}

    def dist(a, b):
        if a not in cache:
            cache[a] = bfs(rows, a)
        return cache[a].get(b, INF)

    return dist


def candidates(rows, r, c):
    h, w = len(rows), len(rows[0])
    if rows[r][c] != "#":
        return [(r, c)]
    return [(nr, nc) for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1))
            if 0 <= nr < h and 0 <= nc < w and rows[nr][nc] != "#"]


def chain_distance(dist, start, end, cand_lists):
    """Shortest walk start -> one candidate of each list, in order -> end (own DP)."""
    best = {start: 0}
    for cands in cand_lists:
        best = {c: min(cost + dist(p, c) for p, cost in best.items()) for c in cands}
    return min(cost + dist(p, end) for p, cost in best.items())


def optimum(dist, start, end, cand_lists):
    """Brute force over every visiting order (small lists only)."""
    return min(
        chain_distance(dist, start, end, [cand_lists[i] for i in perm])
        for perm in itertools.permutations(range(len(cand_lists)))
    )


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def run_cli(text, list_text=None, extra=()):
    """Run python3 -m routeopt on a store written to a temp file."""
    with tempfile.TemporaryDirectory() as tmp:
        store = os.path.join(tmp, "store.txt")
        _write(store, text)
        args = [sys.executable, "-m", "routeopt", store]
        if list_text is not None:
            listing = os.path.join(tmp, "list.txt")
            _write(listing, list_text)
            args += ["--list", listing]
        args += list(extra)
        return subprocess.run(args, cwd=ROOT, capture_output=True, text=True)


def run_args(*args):
    """Run python3 -m routeopt with arbitrary arguments (paths as given)."""
    return subprocess.run([sys.executable, "-m", "routeopt", *args], cwd=ROOT,
                          capture_output=True, text=True)


def check_tour(test, text, sol):
    """Walk the optimized trace and check it is a real walk visiting every product once."""
    rows, start, end, products, listed = read_store(text)
    test.assertEqual(sorted(sol.order), sorted(listed))
    test.assertEqual(len(set(sol.order)), len(listed))
    pos = start
    picks = list(sol.optimized.order)
    moves = 0
    for step in sol.optimized.steps:
        here = (step.row, step.col)
        if step.kind == "move":
            test.assertEqual(abs(here[0] - pos[0]) + abs(here[1] - pos[1]), 1, step)
            test.assertNotEqual(rows[here[0]][here[1]], "#", step)
            moves += 1
        else:
            pid = picks.pop(0)
            name, r, c = products[pid]
            test.assertEqual(here, pos, step)
            test.assertIn(here, candidates(rows, r, c), (pid, step))
        pos = here
    test.assertEqual(pos, end)
    test.assertEqual(moves, sol.optimized.distance)
    test.assertEqual(picks, [])
