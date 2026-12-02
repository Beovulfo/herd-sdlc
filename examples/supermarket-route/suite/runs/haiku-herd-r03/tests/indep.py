"""Independent checks for the tests. Imports no routeopt code.

Own map parser, own BFS, own step-line parser and recount, so the tests never
check the program's numbers with the program's own code.
"""
import re
from collections import deque

STEP = re.compile(r"^step (\d+) t=(\d+)s d=(\d+) at=\((\d+),(\d+)\) (move|pick (\S+) (.+))$")
SUMMARY = re.compile(r"^(optimized|baseline|saving):")


def parse_map(text):
    lines = [ln.strip() for ln in text.splitlines()]
    gi = lines.index("GRID")
    pi = lines.index("PRODUCTS")
    rows = [ln for ln in lines[gi + 1:pi] if ln]
    start = end = None
    for y, r in enumerate(rows):
        for x, ch in enumerate(r):
            if ch == "S":
                start = (x, y)
            if ch == "E":
                end = (x, y)
    products = {}
    for ln in lines[pi + 1:]:
        if not ln:
            continue
        pid, name, xs, ys = [s.strip() for s in ln.split("|")]
        products[pid] = (name, int(xs), int(ys))
    return rows, start, end, products


def walkable(rows, c):
    x, y = c
    return 0 <= y < len(rows) and 0 <= x < len(rows[0]) and rows[y][x] != "#"


def nbrs(c):
    x, y = c
    return [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]


def pick_cells(rows, product_xy):
    if walkable(rows, product_xy):
        return [product_xy]
    return [n for n in nbrs(product_xy) if walkable(rows, n)]


def bfs(rows, src):
    dist = {src: 0}
    dq = deque([src])
    while dq:
        c = dq.popleft()
        for n in nbrs(c):
            if walkable(rows, n) and n not in dist:
                dist[n] = dist[c] + 1
                dq.append(n)
    return dist


def baseline_distance(rows, start, end, pick_order):
    """List-order route distance: nearest pick cell each time, own code."""
    cur = start
    total = 0
    for xy in pick_order:
        cands = pick_cells(rows, xy)
        d = bfs(rows, cur)
        reach = [c for c in cands if c in d]
        best = min(reach, key=lambda c: d[c])
        total += d[best]
        cur = best
    total += bfs(rows, cur)[end]
    return total


def parse_steps(lines):
    """Return (steps, summary). Each step is a dict; raises if a line is malformed."""
    steps = []
    summary = []
    for ln in lines:
        m = STEP.match(ln)
        if m:
            n, t, d, x, y = (int(m.group(i)) for i in range(1, 6))
            kind = "move" if m.group(6) == "move" else "pick"
            steps.append({"n": n, "t": t, "d": d, "at": (x, y), "kind": kind,
                          "pid": m.group(7), "name": m.group(8)})
        elif SUMMARY.match(ln):
            summary.append(ln)
        else:
            raise AssertionError(f"unexpected output line: {ln!r}")
    return steps, summary


def recount(steps):
    """Recompute time and distance from the step trace alone.

    Move: 1 s and 1 cell. Pick: 3 s and no cell. Returns (time, distance, picks).
    Raises AssertionError when a printed running value disagrees.
    """
    t = 0
    d = 0
    picks = 0
    for k, s in enumerate(steps, start=1):
        assert s["n"] == k, f"step numbers not consecutive at step {k}"
        if s["kind"] == "move":
            t += 1
            d += 1
        else:
            t += 3
            picks += 1
        assert s["t"] == t, f"step {k}: printed t={s['t']}s, recounted {t}s"
        assert s["d"] == d, f"step {k}: printed d={s['d']}, recounted {d}"
    return t, d, picks


def is_adjacent(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1
