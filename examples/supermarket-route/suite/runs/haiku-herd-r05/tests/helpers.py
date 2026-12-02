"""Test helpers. Independent of the routeopt package: this module never imports it."""
import json
import os
import random
import subprocess
import sys
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOVES = ((-1, 0), (1, 0), (0, -1), (0, 1))


def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "routeopt.cli", *args],
                          cwd=ROOT, capture_output=True, text=True)


def write(folder, name, text):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def find(rows, char):
    return [(r, c) for r, row in enumerate(rows) for c, ch in enumerate(row) if ch == char]


def distances_from(rows, start):
    """Plain BFS over every non-'#' cell. Returns {(r, c): steps}."""
    h, w = len(rows), len(rows[0])
    dist = {start: 0}
    queue = deque([start])
    while queue:
        r, c = queue.popleft()
        for dr, dc in MOVES:
            nr, nc = r + dr, c + dc
            if 0 <= nr < h and 0 <= nc < w and rows[nr][nc] != "#" and (nr, nc) not in dist:
                dist[(nr, nc)] = dist[(r, c)] + 1
                queue.append((nr, nc))
    return dist


def pick_cell(rows, product_rc, reach):
    """Floor product: pick by standing on it. Shelf '#': first reachable neighbour, up/down/left/right."""
    r, c = product_rc
    if rows[r][c] != "#":
        candidates = [(r, c)]
    else:
        candidates = [(r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)]
    for rr, cc in candidates:
        if (rr, cc) in reach:
            return (rr, cc)
    return None


def random_store(rng, h, w, count, wall_rate=0.2):
    """Random store with the exit reachable. Returns (rows, products) with products (id, name, r, c)."""
    while True:
        grid = [["#" if rng.random() < wall_rate else "." for _ in range(w)] for _ in range(h)]
        grid[0][0] = "S"
        grid[h - 1][w - 1] = "E"
        rows = ["".join(row) for row in grid]
        reach = distances_from(rows, (0, 0))
        if (h - 1, w - 1) in reach:
            break
    cells = []
    for r in range(h):
        for c in range(w):
            if (r, c) in ((0, 0), (h - 1, w - 1)):
                continue
            if rows[r][c] == "." and (r, c) in reach:
                cells.append((r, c))
            elif rows[r][c] == "#" and pick_cell(rows, (r, c), reach) is not None:
                cells.append((r, c))
    chosen = rng.sample(cells, min(count, len(cells)))
    products = [(str(i), f"item{i}", r, c) for i, (r, c) in enumerate(chosen, 1)]
    return rows, products


def map_text(rows, products, listed=None):
    """Map file text. listed: product ids in list order, written as id:name lines."""
    lines = ["[map]", *rows, "[products]"]
    lines += [f"{pid}:{name}@{r},{c}" for pid, name, r, c in products]
    if listed is not None:
        names = {pid: name for pid, name, _, _ in products}
        lines.append("[list]")
        lines += [f"{pid}:{names[pid]}" for pid in listed]
    return "\n".join(lines) + "\n"


def check_route(rows, listed, products, records):
    """Validate a simulate trace independently. Returns the number of moves."""
    by_id = {pid: (r, c) for pid, _, r, c in products}
    start = find(rows, "S")[0]
    exit_cell = find(rows, "E")[0]
    prev = start
    picked = []
    moves = 0
    for number, rec in enumerate(records, 1):
        assert rec["step"] == number, f"step numbering broke at {number}"
        cell = tuple(rec["cell"])
        assert rows[cell[0]][cell[1]] != "#", f"walked onto a wall at {cell}"
        if rec["action"] == "move":
            assert abs(cell[0] - prev[0]) + abs(cell[1] - prev[1]) == 1, f"move not 4-adjacent at {cell}"
            moves += 1
        elif rec["action"] == "pick":
            assert cell == prev, "a pick must happen where the delivery guy stands"
            pid = rec["product"]
            pr, pc = by_id[pid]
            ok = cell == (pr, pc) or (rows[pr][pc] == "#" and abs(pr - cell[0]) + abs(pc - cell[1]) == 1)
            assert ok, f"product {pid} picked from a cell not next to it"
            picked.append(pid)
        elif rec["action"] == "exit":
            assert cell == exit_cell and number == len(records), "exit must be the last step at E"
        else:
            raise AssertionError(f"unknown action {rec['action']}")
        prev = cell
    assert sorted(picked) == sorted(listed), f"picked {sorted(picked)} but list is {sorted(listed)}"
    assert records[-1]["action"] == "exit", "trace must end with the exit"
    return moves


def parse_trace(stdout):
    return [json.loads(line) for line in stdout.splitlines() if line.strip()]
