"""Synthetic supermarkets (any size/layout) and shopping lists for demos/tests."""
from __future__ import annotations

import random

from .store import StoreMap, Product

_BASE = ("Milk Bread Eggs Butter Cheese Yogurt Apple Banana Tomato Onion Potato Rice Pasta Flour Sugar "
         "Salt Coffee Tea Cereal Juice Water Soda Beer Wine Chips Cookies Chocolate Soap Shampoo Tissue "
         "Detergent Chicken Beef Pork Fish Ham Beans Corn Oil Vinegar Sauce Jam Honey Nuts Pizza Icecream "
         "Lettuce Carrot Lemon Garlic Mustard Ketchup Diapers Batteries Foil Bags Sponge Toothpaste").split()
_VAR = ("Mini Maxi Bio Light Family Classic Fresh Gold 500g 1L 2L Pack").split()


def _grid(layout, w, h, rng, lshape):
    if w < 16 or h < 16:
        raise ValueError("store must be at least 16x16 cells")
    g = [["."] * w for _ in range(h)]
    for x in range(w):
        g[0][x] = g[h - 1][x] = "#"
    for y in range(h):
        g[y][0] = g[y][w - 1] = "#"
    if layout == "aisles":      # classic double-sided gondolas + cross aisles + back-wall shelf
        for x in range(2, w - 2):
            g[1][x] = "S"
            if (x - 2) % 4 in (0, 1):
                for y in range(4, h - 7):
                    if (y - 4) % 16 not in (14, 15):
                        g[y][x] = "S"
    elif layout == "islands":   # random shelf blocks, any orientation, free-form
        for _ in range(w * h // 30):
            rw, rh = (2, rng.randint(3, 10)) if rng.random() < .5 else (rng.randint(3, 10), 2)
            x, y = rng.randint(2, w - 2 - rw), rng.randint(3, h - 6 - rh)
            if all(g[j][i] != "S" for j in range(y - 1, y + rh + 1) for i in range(x - 1, x + rw + 1)):
                for j in range(y, y + rh):
                    for i in range(x, x + rw):
                        g[j][i] = "S"
    else:
        raise ValueError(f"unknown layout {layout!r}")
    if lshape:                  # non-rectangular footprint
        for y in range(int(h * .4)):
            for x in range(int(w * .6), w):
                g[y][x] = "#"
    g[h - 2][1] = "E"
    g[h - 2][w - 2] = "K"
    return ["".join(r) for r in g]


def generate_store(layout="aisles", width=60, height=40, n_products=None, seed=0,
                   lshape=False, cell_size_m=1.0):
    """Return a JSON-serialisable map dict. One product per shelf cell that
    touches a reachable aisle (n_products caps/samples them)."""
    rng = random.Random(seed)
    grid = _grid(layout, width, height, rng, lshape)
    probe = StoreMap(grid, [])
    cells = []
    for y, row in enumerate(grid):
        for x, ch in enumerate(row):
            if ch == "S":
                i = probe.idx(x, y)
                if any(probe.walk[i + o] and probe.reachable[i + o] >= 0 for o in probe.offsets):
                    cells.append((y, x))
    if n_products is not None and n_products < len(cells):
        cells = sorted(rng.sample(cells, n_products))
    products = [{"id": f"P{i + 1:05d}", "name": f"{rng.choice(_BASE)} {rng.choice(_VAR)}", "x": x, "y": y}
                for i, (y, x) in enumerate(cells)]
    return {"name": f"{layout}-{width}x{height}-seed{seed}", "cell_size_m": cell_size_m,
            "grid": grid, "products": products}


def random_list(map_dict, k, rng):
    """k random products as 'id:short name' lines, in a random (customer) order."""
    prods = rng.sample(map_dict["products"], k)
    return "\n".join(f"{p['id']}:{p['name']}" for p in prods) + "\n"
