"""Shared helpers. The distance code here is separate from routeopt.planner on purpose."""

import os
import subprocess
import sys
import tempfile
from collections import deque

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "tests", "data")
WALK = ".S"


def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "routeopt", *args], cwd=ROOT,
                          capture_output=True, text=True, timeout=300)


def write_tmp(text, suffix=".map", data=None):
    fd, path = tempfile.mkstemp(suffix=suffix)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data if data is not None else text.encode("utf-8"))
    return path


def flood(grid, start):
    """Cells reachable from start (set of (r, c)). Independent of routeopt."""
    rows, cols = len(grid), len(grid[0])
    seen = {start}
    queue = deque([start])
    while queue:
        r, c = queue.popleft()
        for rr, cc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            if 0 <= rr < rows and 0 <= cc < cols and (rr, cc) not in seen and grid[rr][cc] in WALK:
                seen.add((rr, cc))
                queue.append((rr, cc))
    return seen


def start_of(grid):
    for r, line in enumerate(grid):
        for c, ch in enumerate(line):
            if ch == "S":
                return (r, c)
    raise AssertionError("no S")


def face_of(grid, cell, reach):
    """Pick cell for a product sitting at cell, using the documented face order. None if unreachable."""
    r, c = cell
    if grid[r][c] in WALK:
        return cell if cell in reach else None
    for dr, dc in ((-1, 0), (0, -1), (1, 0), (0, 1)):
        face = (r + dr, c + dc)
        if face in reach:
            return face
    return None


def bfs_len(grid, a, b):
    """Shortest walking path length in cells from a to b (independent BFS)."""
    if a == b:
        return 0
    rows, cols = len(grid), len(grid[0])
    dist = {a: 0}
    queue = deque([a])
    while queue:
        r, c = queue.popleft()
        for rr, cc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            if 0 <= rr < rows and 0 <= cc < cols and (rr, cc) not in dist and grid[rr][cc] in WALK:
                dist[(rr, cc)] = dist[(r, c)] + 1
                if (rr, cc) == b:
                    return dist[(rr, cc)]
                queue.append((rr, cc))
    return None


def parse_trace(text):
    """Parse simulate output lines into dicts. Separate parser from routeopt.sim."""
    events = []
    for line in text.strip().splitlines():
        fields = dict(part.split("=", 1) for part in line.split(" ", 4)[:4])
        event = line.split(" event=", 1)[1]
        r, c = (int(x) for x in fields["pos"].split(","))
        events.append({"step": int(fields["step"]), "t": float(fields["t"]),
                       "distance": float(fields["distance"]), "row": r, "col": c, "event": event})
    return events
