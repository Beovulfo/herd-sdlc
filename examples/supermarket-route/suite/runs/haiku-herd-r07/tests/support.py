"""Shared helpers for the tests: map generators, CLI runner, separate BFS checks.

The BFS and parsing here are written independently of the router package, so the
tests check the router against a second implementation.
"""
import os
import random
import subprocess
import sys
from collections import deque

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WALK = (".", "S")


def run_cli(*args):
    """Run python3 -m router with args from the project root. Returns (code, stdout, stderr)."""
    proc = subprocess.run(
        [sys.executable, "-m", "router", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    return proc.returncode, proc.stdout, proc.stderr


def fixture(*parts):
    return os.path.join(ROOT, "fixtures", *parts)


def render(rows, products, list_lines=None):
    """Map text from rows (lists of chars) and products [(id, name, r, c)]."""
    lines = ["GRID"] + ["".join(row) for row in rows] + ["END", "PRODUCTS"]
    for pid, name, r, c in products:
        lines.append("%s:%s @ %d,%d" % (pid, name, r, c))
    if list_lines is not None:
        lines.append("LIST")
        lines.extend(list_lines)
    return "\n".join(lines) + "\n"


def parse_rows(map_text):
    """Grid rows from map text (independent of the router parser)."""
    rows, inside = [], False
    for raw in map_text.splitlines():
        line = raw.strip()
        if line == "GRID":
            inside = True
        elif line == "END":
            break
        elif inside and line:
            rows.append(list(line))
    return rows


def parse_products(map_text):
    """{id: (name, r, c)} from the PRODUCTS block of map text."""
    out, inside = {}, False
    for raw in map_text.splitlines():
        line = raw.strip()
        if line == "PRODUCTS":
            inside = True
        elif line == "LIST":
            inside = False
        elif inside and line:
            left, right = line.split("@")
            pid, name = left.split(":", 1)
            r, c = (int(x) for x in right.split(","))
            out[pid.strip()] = (name.strip(), r, c)
    return out


def bfs(rows, source):
    """Walking distance map from source over walkable cells: {(r, c): d}."""
    dist = {source: 0}
    queue = deque([source])
    while queue:
        r, c = queue.popleft()
        for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            if 0 <= nr < len(rows) and 0 <= nc < len(rows[0]) and rows[nr][nc] in WALK:
                if (nr, nc) not in dist:
                    dist[(nr, nc)] = dist[(r, c)] + 1
                    queue.append((nr, nc))
    return dist


def station(rows):
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            if ch == "S":
                return (r, c)
    raise ValueError("no station")


def access_cells(rows, reach, r, c):
    """Walkable reachable neighbours of cell (r, c)."""
    out = []
    for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
        if 0 <= nr < len(rows) and 0 <= nc < len(rows[0]):
            if (nr, nc) in reach:
                out.append((nr, nc))
    return out


def reachable_products(map_text):
    """Ids of products with at least one walkable reachable neighbour."""
    rows = parse_rows(map_text)
    reach = bfs(rows, station(rows))
    prods = parse_products(map_text)
    return [pid for pid, (_, r, c) in prods.items() if access_cells(rows, reach, r, c)]


def _interior(rows, r, c):
    return 0 < r < len(rows) - 1 and 0 < c < len(rows[0]) - 1


def _base_grid(rows_n, cols_n):
    grid = [["#"] * cols_n for _ in range(rows_n)]
    for r in range(1, rows_n - 1):
        for c in range(1, cols_n - 1):
            grid[r][c] = "."
    grid[1][0] = "S"
    return grid


def aisle_map(rows_n, cols_n, n_products, rng):
    """Supermarket with parallel shelf bars; corridors on rows 1 and rows_n-2 and between bars."""
    grid = _base_grid(rows_n, cols_n)
    shelves = []
    for r in range(2, rows_n - 2):
        for c in range(2, cols_n - 1):
            if c % 3 == 2:
                grid[r][c] = "#"
                shelves.append((r, c))
    return grid, _place(grid, shelves, n_products, rng)


def hall_map(rows_n, cols_n, n_products, rng, islands=None):
    """Open hall with random 2x2 shelf islands."""
    grid = _base_grid(rows_n, cols_n)
    islands = islands if islands is not None else max(4, rows_n * cols_n // 90)
    cells = []
    for _ in range(islands):
        r = rng.randrange(2, rows_n - 3)
        c = rng.randrange(3, cols_n - 3)
        for dr in (0, 1):
            for dc in (0, 1):
                grid[r + dr][c + dc] = "#"
                cells.append((r + dr, c + dc))
    return grid, _place(grid, cells, n_products, rng)


def maze_map(rows_n, cols_n, n_products, rng, density=0.3):
    """Random obstacles; products on obstacle cells that a walk can reach."""
    grid = _base_grid(rows_n, cols_n)
    cells = []
    for r in range(1, rows_n - 1):
        for c in range(2, cols_n - 1):
            if rng.random() < density:
                grid[r][c] = "#"
                cells.append((r, c))
    return grid, _place(grid, cells, n_products, rng)


def ring_map(rows_n, cols_n, n_products, rng):
    """A ring corridor around one large central block; only its outer cells are reachable."""
    grid = _base_grid(rows_n, cols_n)
    cells = []
    for r in range(4, rows_n - 4):
        for c in range(4, cols_n - 4):
            grid[r][c] = "#"
            cells.append((r, c))
    return grid, _place(grid, cells, n_products, rng)


def _place(grid, shelf_cells, n_products, rng):
    """Pick product cells among shelf cells with a reachable access cell. Returns products."""
    rows = [list(row) for row in grid]
    reach = bfs(rows, station(rows))
    usable = [
        (r, c) for (r, c) in shelf_cells if access_cells(rows, reach, r, c)
    ]
    rng.shuffle(usable)
    chosen = sorted(usable[:n_products])
    rng.shuffle(chosen)
    names = ["Milk", "Eggs", "Salt", "Rice", "Pasta", "Bread", "Tea", "Jam", "Oil", "Soap",
             "Flour", "Sugar", "Beans", "Honey", "Butter", "Cheese", "Juice", "Water"]
    products = []
    for i, (r, c) in enumerate(chosen, 1):
        name = "%s%d" % (names[(i - 1) % len(names)], i)
        products.append((str(i), name, r, c))
    return products


def map_text(grid, products, list_lines=None):
    return render(grid, products, list_lines)


def shuffled_list(products, size, rng):
    """Customer list: a random subset of products in random order, as id:name lines."""
    picked = rng.sample(products, size)
    return ["%s:%s" % (pid, name) for pid, name, _, _ in picked]
