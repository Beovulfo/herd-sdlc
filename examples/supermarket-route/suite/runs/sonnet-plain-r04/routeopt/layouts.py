"""Synthetic store generators (to test the optimizer on varied layouts)."""
import random
from collections import deque
from .store import Store, Product

LAYOUTS = ("aisles", "racetrack", "irregular")
CATS = ("milk bread apple rice pasta tuna soap cola coffee tea eggs cheese yogurt cereal oil flour "
        "sugar salt jam water beer wine chips candy ham fish beef chicken onion tomato potato "
        "lemon shampoo paper foil rolls beans corn juice honey butter cream nuts").split()
VARS = ("s", "m", "l", "xl", "bio", "lite", "mini", "duo")
FRONT = 12  # rows at the bottom kept free for entrance / checkout area


def _rect(g, x0, y0, x1, y1, v=1):
    for y in range(max(y0, 0), min(y1, len(g))):
        for x in range(max(x0, 0), min(x1, len(g[0]))):
            g[y][x] = v


def _aisles(g, w, h, rng):
    for y0 in range(6, h - FRONT - 2, 6):
        gaps = [x for x in range(6 + 36, w - 10, 40)]
        xs = [6] + [v for gx in gaps for v in (gx, gx + 4)] + [w - 6]
        for a, b in zip(xs[0::2], xs[1::2]):
            _rect(g, a, y0, b, y0 + 2)


def _racetrack(g, w, h, rng):
    for x0 in range(6, w - 8, 6):
        y = 6
        while y < h - FRONT - 2:
            seg = rng.randint(12, 40)
            _rect(g, x0, y, x0 + 2, min(y + seg, h - FRONT - 2))
            y += seg + 4
    cx, cy = w // 2, (h - FRONT) // 2   # big central island (bakery / deli)
    _rect(g, cx - 12, cy - 6, cx + 12, cy + 6, 0)
    _rect(g, cx - 9, cy - 4, cx + 9, cy + 4, 1)


def _irregular(g, w, h, rng):
    for _ in range(int(w * h / 120)):
        a, b = rng.randint(2, 3), rng.randint(5, 35)
        bw, bh = (a, b) if rng.random() < .5 else (b, a)
        x, y = rng.randint(6, w - 6 - bw), rng.randint(6, h - FRONT - 3 - bh)
        ok = all(not g[yy][xx] for yy in range(max(y - 3, 0), min(y + bh + 3, h))
                 for xx in range(max(x - 3, 0), min(x + bw + 3, w)))
        if ok:
            _rect(g, x, y, x + bw, y + bh)


def generate_store(layout="aisles", width=160, height=100, n_products=400, seed=0, cell_m=0.5):
    if layout not in LAYOUTS:
        raise ValueError(f"layout must be one of {LAYOUTS}")
    if width < 50 or height < 40:
        raise ValueError("store must be at least 50x40 cells")
    rng = random.Random(seed)
    g = [[0] * width for _ in range(height)]
    {"aisles": _aisles, "racetrack": _racetrack, "irregular": _irregular}[layout](g, width, height, rng)
    _rect(g, 0, 0, width, 2)                      # walls (2 cells thick, shelved)
    _rect(g, 0, 0, 2, height)
    _rect(g, width - 2, 0, width, height)
    _rect(g, 0, height - 2, width, height)
    start, end = (4, height - 5), (width - 8, height - 5)
    # reachable component from start
    seen = {start}
    q = deque([start])
    while q:
        x, y = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < width and 0 <= ny < height and not g[ny][nx] and (nx, ny) not in seen:
                seen.add((nx, ny))
                q.append((nx, ny))
    cand = [(x, y) for y in range(height) for x in range(width) if g[y][x] and
            any((x + dx, y + dy) in seen for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))]
    rng.shuffle(cand)
    prods = [Product(f"P{i + 1:05d}", f"{rng.choice(CATS)}-{rng.choice(VARS)}", x, y)
             for i, (x, y) in enumerate(cand[:n_products])]
    rows = ["".join("#" if c else "." for c in r) for r in g]
    for (x, y), ch in ((start, "S"), (end, "E")):
        rows[y] = rows[y][:x] + ch + rows[y][x + 1:]
    return Store(f"{layout}-{width}x{height}-s{seed}", rows, prods, cell_m)


def random_list(store, n, seed=0):
    rng = random.Random(seed)
    ids = rng.sample(sorted(store.products), min(n, len(store.products)))
    return [store.products[i] for i in ids]
