"""Make supermarket maps and customer lists for tests and demos. Standard library only.

Families: aisles (shelf bars with cross gaps), islands (open floor with blocks),
blobs (random interior walls, border kept open), serpentine (one winding corridor).
"""

from __future__ import annotations

import random

FAMILIES = ("aisles", "islands", "blobs", "serpentine")

NAMES = (
    "milk", "bread", "eggs", "rice", "pasta", "apples", "bananas", "tomato", "onion",
    "butter", "cheese", "yogurt", "water", "juice", "coffee", "tea", "sugar", "flour",
    "salt", "oil", "ham", "soap", "candle", "cereal", "honey", "jam", "beans", "carrots",
    "lemon", "potato",
)


def _flood(rows: list[str], start: tuple) -> set:
    h, w = len(rows), len(rows[0])
    seen = {start}
    stack = [start]
    while stack:
        r, c = stack.pop()
        for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            if 0 <= nr < h and 0 <= nc < w and (nr, nc) not in seen and rows[nr][nc] != "#":
                seen.add((nr, nc))
                stack.append((nr, nc))
    return seen


def _aisles(rng, w: int, h: int):
    grid = [["."] * w for _ in range(h)]
    for r in range(2, h - 2):
        if r % 4 == 2:
            for c in range(2, w - 2):
                if c % 12 != 6:
                    grid[r][c] = "#"
    return grid, (h - 1, 0), (h - 1, w - 1)


def _islands(rng, w: int, h: int):
    grid = [["."] * w for _ in range(h)]
    for _ in range(max(1, w * h // 150)):
        bw, bh = rng.randint(2, 4), rng.randint(2, 3)
        if w - 2 - bw < 2 or h - 2 - bh < 2:
            continue
        c0 = rng.randint(2, w - 2 - bw)
        r0 = rng.randint(2, h - 2 - bh)
        for r in range(r0, r0 + bh):
            for c in range(c0, c0 + bw):
                grid[r][c] = "#"
    return grid, (h - 1, 0), (h - 1, w - 1)


def _blobs(rng, w: int, h: int):
    grid = [
        ["#" if (0 < r < h - 1 and 0 < c < w - 1 and rng.random() < 0.22) else "."
         for c in range(w)]
        for r in range(h)
    ]
    return grid, (h - 1, 0), (h - 1, w - 1)


def _serpentine(w: int, h: int):
    grid = [["."] * w for _ in range(h)]
    for r in range(1, h - 1, 2):
        gap = w - 1 if ((r - 1) // 2) % 2 == 0 else 0
        for c in range(w):
            if c != gap:
                grid[r][c] = "#"
    last = h - 1 if (h - 1) % 2 == 0 else h - 2
    end = (last, w - 1) if (last // 2) % 2 == 0 else (last, 0)
    return grid, (0, 0), end


def make_map(family: str, rng: random.Random, width: int, height: int):
    """Return (rows, start, end) for one layout family."""
    if family not in FAMILIES:
        raise ValueError(f"unknown family {family!r}")
    if width < 5 or height < 5:
        raise ValueError("a map must be at least 5x5")
    if family == "serpentine":
        grid, start, end = _serpentine(width, height)
    elif family == "aisles":
        grid, start, end = _aisles(rng, width, height)
    elif family == "islands":
        grid, start, end = _islands(rng, width, height)
    else:
        grid, start, end = _blobs(rng, width, height)
    grid[start[0]][start[1]] = "S"
    grid[end[0]][end[1]] = "E"
    rows = ["".join(line) for line in grid]
    if end not in _flood(rows, start):
        raise ValueError("generated layout is not connected")
    return rows, start, end


def _place(rows: list[str], start, end, rng: random.Random, count: int):
    h, w = len(rows), len(rows[0])
    reach = _flood(rows, start)
    spots = []
    for r in range(h):
        for c in range(w):
            if (r, c) in (start, end):
                continue
            if rows[r][c] == "#":
                if any((r + dr, c + dc) in reach for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1))):
                    spots.append((r, c))
            elif (r, c) in reach:
                spots.append((r, c))
    if count > len(spots):
        raise ValueError(f"only {len(spots)} product spots on this map, {count} asked")
    return rng.sample(spots, count)


def generate(family: str, seed: int, width: int, height: int, n: int,
             list_size: int | None = None, order: str = "random") -> str:
    """Return a store file as text. n products are localised on the map; the LIST holds
    list_size of them, in random order ("random") or by id ("id")."""
    rng = random.Random(seed)
    rows, start, end = make_map(family, rng, width, height)
    cells = _place(rows, start, end, rng, n)
    products = [
        (str(i + 1), f"{NAMES[rng.randrange(len(NAMES))]}{i + 1}", r, c)
        for i, (r, c) in enumerate(cells)
    ]
    size = n if list_size is None else list_size
    chosen = rng.sample(products, size)
    if order == "id":
        chosen = sorted(chosen, key=lambda p: int(p[0]))
    elif order != "random":
        raise ValueError(f"unknown order {order!r}")
    lines = ["MAP", *rows, "PRODUCTS"]
    lines += [f"{pid}:{name}:{r}:{c}" for pid, name, r, c in products]
    lines.append("LIST")
    lines += [f"{pid}:{name}" for pid, name, _, _ in chosen]
    return "\n".join(lines) + "\n"
