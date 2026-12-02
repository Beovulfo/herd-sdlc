"""Test helpers: store generators, flood-fill reachability, CLI runner and output parsers.

Nothing here imports the routeopt package, so generators and reachability are
independent of the code under test.
"""
import atexit
import itertools
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import deque

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
NAMES = ["bread", "milk", "eggs", "rice", "pasta", "beans", "tea", "jam", "salt", "oil", "cheese", "apple"]
_DIR = tempfile.mkdtemp(prefix="routeopt-tests-")
_COUNTER = itertools.count()
atexit.register(shutil.rmtree, _DIR, True)

TRACE_LINE = re.compile(
    r"^\[(list-order|optimized)\] step (\d+) "
    r"(?:move to \((\d+),(\d+)\)|pick (\S+):(.+) at \((\d+),(\d+)\)) "
    r"time=(\d+) distance=(\d+)$"
)
SUMMARY = re.compile(
    r"^list-order: distance=(\d+) time=(\d+)\n"
    r"optimized: distance=(\d+) time=(\d+)\n"
    r"time-saving: (-?\d+\.\d)%$",
    re.M,
)


def save(text):
    """Write text to a new file in a temporary folder; return its path."""
    path = os.path.join(_DIR, f"input-{next(_COUNTER)}.txt")
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    return path


def run_cli(*args):
    """Run python3 -m routeopt with args from the project root. Returns (code, stdout, stderr, seconds)."""
    start = time.monotonic()
    proc = subprocess.run(
        [sys.executable, "-m", "routeopt", *args],
        cwd=ROOT, capture_output=True, text=True,
    )
    return proc.returncode, proc.stdout, proc.stderr, time.monotonic() - start


def summary(out):
    match = SUMMARY.search(out)
    if not match:
        raise AssertionError("no summary in output:\n" + out)
    ld, lt, od, ot, saving = match.groups()
    return {
        "list_distance": int(ld), "list_time": int(lt),
        "opt_distance": int(od), "opt_time": int(ot),
        "saving": float(saving),
    }


def parse_trace(out):
    """Strictly parse every trace line (lines starting with '['); a bad line raises."""
    steps = []
    for line in out.splitlines():
        if not line.startswith("["):
            continue
        m = TRACE_LINE.match(line)
        if not m:
            raise AssertionError("trace line does not match the format: " + line)
        route, step, mr, mc, pid, name, pr, pc, time_, dist = m.groups()
        if mr is not None:
            steps.append({"route": route, "step": int(step), "kind": "move",
                          "r": int(mr), "c": int(mc), "pid": None, "time": int(time_),
                          "distance": int(dist)})
        else:
            steps.append({"route": route, "step": int(step), "kind": "pick",
                          "r": int(pr), "c": int(pc), "pid": pid, "name": name,
                          "time": int(time_), "distance": int(dist)})
    return steps


def make_rows(kind, height, width, rng):
    """Map rows (strings). kind: open, aisles (shelf rows with gaps), or random walls."""
    grid = []
    for r in range(height):
        row = []
        for c in range(width):
            if kind == "open":
                ch = "."
            elif kind == "aisles":
                ch = "#" if (r % 4 == 2 and 1 <= c <= width - 2) else "."
            else:
                ch = "#" if rng.random() < 0.3 else "."
            row.append(ch)
        grid.append(row)
    grid[height - 1][0] = "S"
    for r, c in ((height - 2, 0), (height - 1, 1)):
        if grid[r][c] == "#":
            grid[r][c] = "."
    return ["".join(row) for row in grid]


def start_of(rows):
    for r, row in enumerate(rows):
        if "S" in row:
            return (r, row.index("S"))
    raise ValueError("no S")


def reachable(rows, start):
    """Flood fill from start over floor and S cells. Returns a set of (row, col)."""
    h, w = len(rows), len(rows[0])
    seen = {start}
    queue = deque([start])
    while queue:
        r, c = queue.popleft()
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < h and 0 <= nc < w and (nr, nc) not in seen and rows[nr][nc] in ".S":
                seen.add((nr, nc))
                queue.append((nr, nc))
    return seen


def can_be_picked(rows, reach, cell):
    """True when a product on cell can be picked from a reachable cell (flood-fill rule)."""
    r, c = cell
    if rows[r][c] in ".S":
        return cell in reach
    return any((r + dr, c + dc) in reach for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)))


def candidate_cells(rows, reach):
    cells = []
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            if ch != "S" and can_be_picked(rows, reach, (r, c)):
                cells.append((r, c))
    return cells


def random_store(rng, kind, height, width, n_products):
    """A map and products on reachable cells. Returns (rows, products), products = [(pid, name, (r, c))]."""
    rows = make_rows(kind, height, width, rng)
    reach = reachable(rows, start_of(rows))
    cells = candidate_cells(rows, reach)
    chosen = rng.sample(cells, min(n_products, len(cells)))
    products = [(str(100 + i), f"{rng.choice(NAMES)}{i}", cell) for i, cell in enumerate(chosen)]
    return rows, products


def store_text(rows, products, requested):
    """Store file text. requested is a list of product ids, listed as id:name."""
    names = {pid: name for pid, name, _ in products}
    lines = ["MAP", *rows, "PRODUCTS"]
    lines += [f"{pid}:{name}@{r},{c}" for pid, name, (r, c) in products]
    lines.append("LIST")
    lines += [f"{pid}:{names.get(pid, 'ghost')}" for pid in requested]
    return "\n".join(lines) + "\n"
