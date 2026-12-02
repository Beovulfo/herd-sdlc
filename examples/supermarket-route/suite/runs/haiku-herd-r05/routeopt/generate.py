"""Generated stores and the deterministic seeded benchmark."""
import random

from .model import parse_store, parse_list
from .planner import Problem, best_order
from .simulate import run

LAYOUTS = ("aisles", "open", "random", "spiral")


def make_store_text(kind, height, width, count, rng):
    """Return (map_text, product_ids) for a generated store with count products."""
    grid = [["." for _ in range(width)] for _ in range(height)]
    if kind == "aisles":
        for r in range(1, height - 1):
            for c in range(width):
                if c % 4 in (1, 2) and c != width - 1:
                    grid[r][c] = "#"
    elif kind == "open":
        for r in range(height):
            for c in range(width):
                if rng.random() < 0.08:
                    grid[r][c] = "#"
    elif kind == "random":
        for r in range(height):
            for c in range(width):
                if rng.random() < 0.25:
                    grid[r][c] = "#"
    elif kind == "spiral":
        for r in range(2, height - 1, 4):
            for c in range(width):
                grid[r][c] = "#"
            gap = width - 1 if (r // 4) % 2 == 0 else 0
            grid[r][gap] = "."
    else:
        raise ValueError(f"unknown layout {kind!r}")
    grid[0][0] = "S"
    grid[height - 1][width - 1] = "E"
    rows = ["".join(row) for row in grid]

    reach = flood(rows, (0, 0))
    if (height - 1, width - 1) not in reach:
        # Random walls cut the exit off: draw again from the same generator.
        return make_store_text(kind, height, width, count, rng)
    candidates = []
    for r in range(height):
        for c in range(width):
            ch = rows[r][c]
            if ch == ".":
                if (r, c) in reach:
                    candidates.append((r, c))
            elif ch == "#" and kind in ("aisles", "open", "random"):
                if any((r + dr, c + dc) in reach for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1))):
                    candidates.append((r, c))
    if kind == "aisles":
        shelves = [p for p in candidates if rows[p[0]][p[1]] == "#"]
        floors = [p for p in candidates if rows[p[0]][p[1]] == "."]
        picks = shelves if len(shelves) >= count else shelves + floors
    else:
        picks = candidates
    picked = rng.sample(picks, min(count, len(picks)))
    products = []
    lines = []
    for number, (r, c) in enumerate(sorted(picked), 1):
        pid = str(number)
        products.append(pid)
        lines.append(f"{pid}:item{number}@{r},{c}")
    text = "[map]\n" + "\n".join(rows) + "\n[products]\n" + "\n".join(lines) + "\n"
    return text, products


def flood(rows, start):
    """Cells reachable from start over non-'#' cells (independent of the planner)."""
    height, width = len(rows), len(rows[0])
    seen = {start}
    stack = [start]
    while stack:
        r, c = stack.pop()
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < height and 0 <= nc < width and rows[nr][nc] != "#" and (nr, nc) not in seen:
                seen.add((nr, nc))
                stack.append((nr, nc))
    return seen


def benchmark(seed=7):
    """Return (lines, passed, saving_pct). Deterministic for a given seed."""
    rng = random.Random(seed)
    specs = [("aisles", 200, 200), ("open", 120, 120), ("spiral", 150, 150)]
    list_sizes = (10, 20, 30)
    lines = []
    total_list = 0.0
    total_opt = 0.0
    for kind, height, width in specs:
        text, ids = make_store_text(kind, height, width, 60, rng)
        store = parse_store(text)
        for size in list_sizes:
            for trial in range(2):
                chosen = rng.sample(ids, size)
                listed = parse_list("\n".join(chosen), store)
                problem = Problem(store, listed)
                _, base = run(problem, list(range(1, len(listed) + 1)))
                _, opt = run(problem, best_order(problem))
                total_list += base["time_to_prepare_basket"]
                total_opt += opt["time_to_prepare_basket"]
                lines.append(
                    f"case {kind} {height}x{width} size={size} trial={trial}: "
                    f"list_time={base['time_to_prepare_basket']:g} "
                    f"optimized_time={opt['time_to_prepare_basket']:g} "
                    f"list_distance={base['distance_covered']} "
                    f"optimized_distance={opt['distance_covered']}")
    saving = 100.0 * (total_list - total_opt) / total_list if total_list else 0.0
    passed = saving > 30.0
    verdict = "PASS" if passed else "FAIL"
    lines.append(
        f"benchmark seed={seed}: list_time={total_list:g} optimized_time={total_opt:g} "
        f"saving_pct={round(saving, 2):g} threshold=30 {verdict}")
    return lines, passed, saving
