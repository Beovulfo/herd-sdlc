"""Generated supermarket layouts for tests and the benchmark.

Families:
- parallel: shelf rows separated by full-width aisles; side walkways at both ends.
- grid: square shelf blocks separated by one-cell aisles in both directions.
- random: each cell is a shelf with probability 0.3 (may cut the store in parts).
"""

import random
from collections import deque

from .mapio import WALKABLE_CHARS

FAMILIES = ("parallel", "grid", "random")
WORDS = ("milk", "bread", "eggs", "rice", "pasta", "tomato", "apple", "cheese", "tea", "coffee",
         "butter", "yogurt", "water", "juice", "salt", "sugar", "flour", "honey", "oil", "beans")


def make_grid(family, rows, cols, rng):
    grid = [["."] * cols for _ in range(rows)]
    if family == "parallel":
        for r in range(1, rows - 1):
            if r % 4 in (1, 2):
                for c in range(1, cols - 1):
                    grid[r][c] = "#"
    elif family == "grid":
        for r in range(rows):
            for c in range(cols):
                if r % 6 in (1, 2, 3, 4) and c % 6 in (1, 2, 3, 4):
                    grid[r][c] = "#"
    elif family == "random":
        for r in range(rows):
            for c in range(cols):
                if rng.random() < 0.3:
                    grid[r][c] = "#"
        # keep the bottom row and the left column walkable so S is never walled in
        for c in range(cols):
            grid[rows - 1][c] = "."
        for r in range(rows):
            grid[r][0] = "."
    else:
        raise ValueError(f"unknown family {family!r}")
    grid[rows - 1][0] = "S"
    return ["".join(row) for row in grid]


def reachable_from_start(grid):
    rows, cols = len(grid), len(grid[0])
    start = None
    for r in range(rows):
        for c in range(cols):
            if grid[r][c] == "S":
                start = (r, c)
    seen = {start}
    queue = deque([start])
    while queue:
        r, c = queue.popleft()
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            rr, cc = r + dr, c + dc
            if 0 <= rr < rows and 0 <= cc < cols and (rr, cc) not in seen and grid[rr][cc] in WALKABLE_CHARS:
                seen.add((rr, cc))
                queue.append((rr, cc))
    return seen


def pickable_cells(grid, reach):
    """Cells where a product can sit and be picked: floor cells, or shelves with a reachable walkable face."""
    rows, cols = len(grid), len(grid[0])
    out = []
    for r in range(rows):
        for c in range(cols):
            if grid[r][c] in WALKABLE_CHARS:
                if (r, c) in reach:
                    out.append((r, c))
            elif grid[r][c] == "#":
                for dr, dc in ((-1, 0), (0, -1), (1, 0), (0, 1)):
                    rr, cc = r + dr, c + dc
                    if 0 <= rr < rows and 0 <= cc < cols and (rr, cc) in reach:
                        out.append((r, c))
                        break
    return out


def make_products(grid, count, rng):
    """Return a list of (pid, name, row, col) for `count` products on pickable cells (all distinct)."""
    reach = reachable_from_start(grid)
    cells = pickable_cells(grid, reach)
    if len(cells) < count:
        raise ValueError(f"layout has only {len(cells)} pickable cells, need {count}")
    chosen = rng.sample(cells, count)
    products = []
    for i, (r, c) in enumerate(chosen):
        word = WORDS[i % len(WORDS)]
        products.append((f"SKU{i:04d}", f"{word} {i}", r, c))
    return products


def render_map(grid, products, requested=None):
    """Map file text. `requested` is a list of pids for the [list] section, or None."""
    lines = ["[grid]", *grid, "", "[products]"]
    for pid, name, r, c in products:
        lines.append(f"{pid}:{name} @ {r},{c}")
    if requested is not None:
        by_id = {p[0]: p for p in products}
        lines.append("")
        lines.append("[list]")
        for pid in requested:
            lines.append(f"{pid}:{by_id[pid][1]}")
    return "\n".join(lines) + "\n"


def generate(family, rows, cols, n_products, seed, n_requested=None, order="random"):
    """Build a map and a request list. Returns (map_text, requested_pids)."""
    rng = random.Random(seed)
    grid = make_grid(family, rows, cols, rng)
    products = make_products(grid, n_products, rng)
    pids = [p[0] for p in products]
    if n_requested is None:
        requested = []
    else:
        requested = rng.sample(pids, n_requested)
        if order == "sorted":
            requested.sort()
    return render_map(grid, products, requested if n_requested is not None else None), requested
