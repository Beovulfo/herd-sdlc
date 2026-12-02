"""Synthetic supermarket generator (for demos, tests and benchmarks)."""
from __future__ import annotations

import random

from .model import Grid, Product, Store

NAMES = """Milk Butter Yogurt Cheese Eggs Cream Bread Baguette Croissant Bagel Flour Sugar Salt Pepper Rice Pasta
Spaghetti Penne Noodles Oats Cereal Granola Honey Jam Peanut-butter Nutella Coffee Tea Cocoa Juice Cola Water
Soda Beer Wine Cider Vodka Whisky Apples Bananas Oranges Lemons Grapes Pears Melon Berries Tomatoes Potatoes
Onions Garlic Carrots Lettuce Spinach Cucumber Peppers Broccoli Mushrooms Chicken Beef Pork Lamb Sausage Ham
Bacon Salmon Tuna Shrimp Cod Tofu Beans Lentils Chickpeas Corn Peas Soup Sauce Ketchup Mayo Mustard Vinegar
Oil Olives Pickles Chips Crackers Cookies Chocolate Candy Gum Nuts Raisins Ice-cream Pizza Fries Burgers
Detergent Soap Shampoo Toothpaste Tissues Toilet-paper Foil Sponge Bleach Batteries Bulbs Diapers Wipes
Cat-food Dog-food Litter""".split()


def _carve_aisles(w, h, rng):
    g = [["#"] * w for _ in range(h)]
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            g[y][x] = "."
    # perimeter shelves along top wall and left wall
    for x in range(2, w - 2):
        g[1][x] = "#"
    for y in range(2, h - 8):
        g[y][1] = "#"
    # back-to-back shelf blocks: 2 wide, aisle 3 wide, with cross aisles
    cross = sorted(rng.sample(range(5, max(6, h - 14)), k=min(3, max(1, (h - 18) // 12)))) if h > 24 else []
    top, bottom = 4, h - 8
    x = 4
    while x + 2 < w - 3:
        for y in range(top, bottom):
            if any(abs(y - c) <= 1 for c in cross):
                continue
            g[y][x] = g[y][x + 1] = "#"
        x += 5
    return g


def _carve_islands(w, h, rng):
    g = [["#"] * w for _ in range(h)]
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            g[y][x] = "."
    for x in range(2, w - 2):
        g[1][x] = "#"
    # rectangular islands separated by >=2 free cells -> always connected
    placed = []
    for _ in range(w * h // 30):
        bw, bh = rng.randint(2, 12), rng.randint(2, 6)
        x0, y0 = rng.randint(3, max(3, w - bw - 4)), rng.randint(3, max(3, h - bh - 10))
        if x0 + bw > w - 3 or y0 + bh > h - 9:
            continue
        if any(x0 - 3 < px + pw and px - 3 < x0 + bw and y0 - 3 < py + ph and py - 3 < y0 + bh
               for px, py, pw, ph in placed):
            continue
        placed.append((x0, y0, bw, bh))
        for y in range(y0, y0 + bh):
            for x in range(x0, x0 + bw):
                g[y][x] = "#"
    return g


def generate_store(width=80, height=50, n_products=300, layout="aisles", seed=0, transpose=False):
    """Build a random but plausible store. Entrance bottom-left, packing station bottom-right."""
    rng = random.Random(seed)
    w, h = (height, width) if transpose else (width, height)
    g = (_carve_aisles if layout == "aisles" else _carve_islands)(w, h, rng)
    # a few pillars in open areas
    for _ in range(w * h // 400):
        x, y = rng.randint(3, w - 4), rng.randint(h - 7, h - 3)
        if g[y][x] == "." and all(g[y + dy][x + dx] == "." for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
            g[y][x] = "#"
    rows = ["".join(r) for r in g]
    if transpose:
        rows = ["".join(rows[y][x] for y in range(len(rows))) for x in range(len(rows[0]))]
    H, W = len(rows), len(rows[0])
    rows = [list(r) for r in rows]
    start, end = (1, H - 2), (W - 2, H - 2)
    rows[start[1]][start[0]] = rows[end[1]][end[0]] = "."
    store = Store("synthetic-%s-%dx%d-s%d" % (layout, W, H, seed),
                  ["".join(r) for r in rows], start, end, {}, 1.0)
    grid = Grid(store)
    reach = grid.bfs(grid.idx(*start))
    # shelf slots = obstacle cells touching reachable floor (excluding outer wall)
    slots = [(x, y) for y in range(1, H - 1) for x in range(1, W - 1)
             if store.rows[y][x] == "#" and any(reach[c] >= 0 for c in grid.access_cells(x, y))]
    rng.shuffle(slots)
    for i, (x, y) in enumerate(slots[:n_products]):
        base = NAMES[i % len(NAMES)]
        name = base if i < len(NAMES) else f"{base} {i // len(NAMES) + 1}"
        store.products[f"P{i + 1:05d}"] = Product(f"P{i + 1:05d}", name, [(x, y)])
    return store


def sample_list(store, n, seed=0):
    rng = random.Random(seed)
    ids = rng.sample(sorted(store.products), min(n, len(store.products)))
    return ids
