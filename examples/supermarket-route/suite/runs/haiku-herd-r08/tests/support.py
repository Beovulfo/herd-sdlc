"""Shared test helpers.

Generators, flood fills and output checkers here are written separately from the
supermarket package, so a test never checks a result with the code that produced it.
The only project code used is the command line, through run_cli().
"""

import atexit
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from collections import deque

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAMES = ["milk", "eggs", "bread", "rice", "tea", "jam", "oats", "salt",
         "beans", "soap", "pasta", "water", "apples", "cheese", "honey", "coffee"]

STEP_RE = re.compile(
    r"^step (\d+) (?:move (\d+),(\d+)|pick (\S+):(.+?) at (\d+),(\d+)) "
    r"distance=(\S+) time=(\S+)$"
)
KPI_RE = re.compile(r"^KPI strategy=(\S+) time-to-prepare-basket=(\S+) distance-covered=(\S+)$")

_TMP = tempfile.mkdtemp(prefix="supermarket-tests-")
atexit.register(shutil.rmtree, _TMP, True)


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "supermarket.cli", *args],
        cwd=ROOT, capture_output=True, text=True,
    )


def write_file(text, name="scenario.txt"):
    """Write text to a fresh file in the test temp folder and return its path."""
    folder = tempfile.mkdtemp(dir=_TMP)
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def grid_scenario(rows, products, requested=None, list_style="lines"):
    """rows: strings. products: (pid, name, (row, col)). requested: pids in customer order."""
    names = {pid: name for pid, name, _ in products}
    if requested is None:
        requested = [pid for pid, _, _ in products]
    lines = ["GRID", *rows, "PRODUCTS"]
    lines += [f"{pid}:{name}@{r},{c}" for pid, name, (r, c) in products]
    if list_style == "lines":
        lines.append("LIST")
        lines += [f"{pid}:{names[pid]}" for pid in requested]
    else:
        lines.append("LIST")
        lines.append(", ".join(f"{pid}:{names[pid]}" for pid in requested))
    return "\n".join(lines) + "\n"


def parse_grid_scenario(text):
    """Read our own generated grid text: (rows, {pid: (name, (r, c))}, requested pids, has_end)."""
    section = None
    rows, products, requested = [], {}, []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line in ("GRID", "PRODUCTS", "LIST"):
            section = line
            continue
        if section == "GRID":
            rows.append(line)
        elif section == "PRODUCTS":
            pid, rest = line.split(":", 1)
            name, where = rest.rsplit("@", 1)
            r, c = where.split(",")
            products[pid] = (name, (int(r), int(c)))
        elif section == "LIST":
            for token in line.split(","):
                token = token.strip()
                if token:
                    requested.append(token.split(":", 1)[0].strip())
    has_end = any("E" in row for row in rows)
    return rows, products, requested, has_end


def find_cell(rows, ch):
    for r, row in enumerate(rows):
        c = row.find(ch)
        if c >= 0:
            return (r, c)
    return None


def walkable(rows, cell):
    r, c = cell
    return 0 <= r < len(rows) and 0 <= c < len(rows[0]) and rows[r][c] != "#"


def neighbours(rows, cell):
    r, c = cell
    out = []
    for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
        if 0 <= nr < len(rows) and 0 <= nc < len(rows[0]) and rows[nr][nc] != "#":
            out.append((nr, nc))
    return out


def flood(rows, src):
    """Independent BFS over walkable cells: dict cell -> steps from src."""
    dist = {src: 0}
    queue = deque([src])
    while queue:
        cell = queue.popleft()
        for nxt in neighbours(rows, cell):
            if nxt not in dist:
                dist[nxt] = dist[cell] + 1
                queue.append(nxt)
    return dist


def access_cells(rows, cell):
    """Cells a picker can stand on to pick a product at cell."""
    if rows[cell[0]][cell[1]] != "#":
        return [cell]
    return neighbours(rows, cell)


def make_layout(family, rng, rows_n, cols_n):
    """Return (grid as list of char lists, has_end)."""
    if family == "single":
        return [["S"]], False
    if family == "strip":
        grid = [["."] * cols_n]
        grid[0][0], grid[0][-1] = "S", "E"
        return grid, True
    grid = [["."] * cols_n for _ in range(rows_n)]
    if family == "aisles":
        for r in range(1, rows_n - 1):
            for c in range(cols_n):
                if c % 3 == 1:
                    grid[r][c] = "#"
    elif family == "serpentine":
        for k, r in enumerate(range(1, rows_n - 1, 2)):
            grid[r] = ["#"] * cols_n
            grid[r][cols_n - 1 if k % 2 == 0 else 0] = "."
    elif family == "random":
        for r in range(rows_n):
            for c in range(cols_n):
                if rng.random() < 0.28:
                    grid[r][c] = "#"
    elif family == "pockets":
        r0, r1 = rows_n // 3, 2 * rows_n // 3
        c0, c1 = cols_n // 3, 2 * cols_n // 3
        if r1 - r0 >= 2 and c1 - c0 >= 2:
            for r in range(r0, r1 + 1):
                for c in range(c0, c1 + 1):
                    grid[r][c] = "#"
            for r in range(r0 + 1, r1):
                for c in range(c0 + 1, c1):
                    grid[r][c] = "."  # sealed pocket: unreachable from S
    elif family != "open":
        raise ValueError(family)
    grid[0][0] = "S"
    grid[rows_n - 1][cols_n - 1] = "E"
    return grid, True


def make_scenario(family, seed, rows_n, cols_n, count, shelves=True):
    """A generated scenario as text. Only reachable products are requested."""
    rng = random.Random(f"{family}-{seed}-{rows_n}x{cols_n}")
    for _ in range(300):
        grid, has_end = make_layout(family, rng, rows_n, cols_n)
        rows = ["".join(row) for row in grid]
        s = find_cell(rows, "S")
        e = find_cell(rows, "E")
        if not has_end or e in flood(rows, s):
            break
    s = find_cell(rows, "S")
    e = find_cell(rows, "E") if has_end else None
    cands = []
    for r in range(len(rows)):
        for c in range(len(rows[0])):
            ch = rows[r][c]
            if ch in "SE":
                continue
            if ch == "." or (shelves and ch == "#"):
                cands.append((r, c))
    chosen = rng.sample(cands, min(count, len(cands)))
    products = [(str(i + 1), f"{NAMES[i % len(NAMES)]}-{i + 1}", cell) for i, cell in enumerate(chosen)]
    reach = flood(rows, s)
    reachable = [p for p in products if any(a in reach for a in access_cells(rows, p[2]))]
    if not reachable:
        products.append(("0", "salt-0", s))
        reachable = [products[-1]]
    k = rng.randint(1, min(len(reachable), 60))
    requested = [p[0] for p in rng.sample(reachable, k)]
    return grid_scenario(rows, products, requested)


def check_trace(text, stdout, pick_seconds=5.0):
    """Check one default run against the scenario text. Returns (problems, totals)."""
    rows, products, requested, has_end = parse_grid_scenario(text)
    problems = []
    lines = stdout.splitlines()
    if len(lines) < 2 or not lines[0].startswith("ROUTE "):
        return ["no ROUTE line first"], None
    if not KPI_RE.match(lines[-1]):
        return ["no KPI line last"], None
    route_ids = [tok.split(":", 1)[0] for tok in lines[0].split(": ", 1)[1].split()]
    s = find_cell(rows, "S")
    e = find_cell(rows, "E") if has_end else None
    pos = s
    dist, t = 0, 0.0
    picked = []
    moves = 0
    for number, line in enumerate(lines[1:-1], 1):
        m = STEP_RE.match(line)
        if not m:
            problems.append(f"not a step line: {line!r}")
            return problems, None
        if int(m.group(1)) != number:
            problems.append(f"step numbered {m.group(1)}, expected {number}")
        if m.group(2) is not None:
            cell = (int(m.group(2)), int(m.group(3)))
            moves += 1
            if abs(cell[0] - pos[0]) + abs(cell[1] - pos[1]) != 1:
                problems.append(f"step {number}: {cell} is not next to {pos}")
            if not walkable(rows, cell):
                problems.append(f"step {number}: walks onto a shelf {cell}")
            dist += 1
            t += 1
            pos = cell
        else:
            pid = m.group(4)
            cell = (int(m.group(6)), int(m.group(7)))
            where = products[pid][1]
            if cell != pos:
                problems.append(f"step {number}: pick reported at {cell}, picker is at {pos}")
            if walkable(rows, where):
                if where != pos:
                    problems.append(f"step {number}: {pid} is on {where}, picker at {pos}")
            elif pos not in neighbours(rows, where):
                problems.append(f"step {number}: {pid} on shelf {where}, picker at {pos}")
            picked.append(pid)
            t += pick_seconds
        if abs(float(m.group(8)) - dist) > 1e-9 or abs(float(m.group(9)) - t) > 1e-9:
            problems.append(f"step {number}: reported distance/time {m.group(8)}/{m.group(9)}, "
                            f"recounted {dist}/{t}")
    end = e if e is not None else s
    if pos != end:
        problems.append(f"route ends at {pos}, expected {end}")
    if picked != route_ids:
        problems.append(f"picks {picked} differ from ROUTE {route_ids}")
    if sorted(picked) != sorted(requested):
        problems.append(f"picked {sorted(picked)}, requested {sorted(requested)}")
    kpi = KPI_RE.match(lines[-1])
    if abs(float(kpi.group(2)) - t) > 1e-9 or abs(float(kpi.group(3)) - dist) > 1e-9:
        problems.append(f"KPI line {lines[-1]!r} differs from the recount {t}/{dist}")
    return problems, {"distance": dist, "time": t, "picks": len(picked), "moves": moves}


def kpi_values(stdout):
    """Map strategy -> (time, distance) from KPI lines in a --compare run."""
    out = {}
    for line in stdout.splitlines():
        m = KPI_RE.match(line)
        if m:
            out[m.group(1)] = (float(m.group(2)), float(m.group(3)))
    return out
