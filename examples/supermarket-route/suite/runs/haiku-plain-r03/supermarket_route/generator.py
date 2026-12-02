"""Synthetic supermarket generator, used for demos and benchmarks.

Layouts:
  aisles   parallel shelving rows with 3 m aisles and cross-aisle gaps
  L        aisles layout with the top-right corner walled off (L-shaped sales floor)
  islands  random free-standing shelving islands, no shelf rows

Every blocked cell that touches walkable floor and is reachable from the entrance
becomes a product, so the generated map is always routable.
"""
from __future__ import annotations

import random

from .pathing import UNREACHABLE, WalkDistances
from .store import CHECKOUT, ENTRANCE, FLOOR, WALL, Store

LAYOUTS = ("aisles", "L", "islands")

BRANDS = ["Alpha", "Bonaterra", "Caro", "Delta", "Estrella", "Fresco", "Gold",
          "Harvest", "Iberia", "Juno", "Kalina", "Lumen"]
KINDS = ["Milk", "Yogurt", "Butter", "Cheese", "Eggs", "Bread", "Rice", "Pasta", "Flour",
         "Sugar", "Coffee", "Tea", "Cereal", "Oats", "Honey", "Jam", "Ketchup", "Mustard",
         "Olive oil", "Vinegar", "Tomatoes", "Onions", "Potatoes", "Apples", "Bananas",
         "Lettuce", "Carrots", "Chicken", "Ham", "Salmon", "Tuna", "Beans", "Lentils",
         "Water", "Juice", "Cola", "Beer", "Wine", "Soap", "Shampoo", "Detergent", "Tissues"]
SIZES = ["250g", "500g", "1kg", "1L", "2L", "6 pack", "330ml", "x12"]


def generate_store(width_m: float, height_m: float, cell_m: float = 0.5,
                   layout: str = "aisles", seed: int = 0, fill: float = 1.0,
                   name: str | None = None) -> dict:
    if layout not in LAYOUTS:
        raise ValueError(f"layout must be one of {LAYOUTS}")
    if not 0 < fill <= 1:
        raise ValueError("fill must be in (0, 1]")
    rng = random.Random(seed)
    w = round(width_m / cell_m)
    h = round(height_m / cell_m)
    if w < 20 or h < 20:
        raise ValueError("store is too small (need at least 20x20 cells)")

    g = [[FLOOR] * w for _ in range(h)]
    for x in range(w):
        g[0][x] = WALL
        g[h - 1][x] = WALL
    for y in range(h):
        g[y][0] = WALL
        g[y][w - 1] = WALL

    aisle = max(2, round(3.0 / cell_m))     # 3 m aisles
    margin = max(2, round(2.0 / cell_m))   # 2 m side margin
    block = 5 * aisle

    if layout == "islands":
        for _ in range(max(1, (w * h) // 500)):
            iw = rng.randint(4, 3 * aisle)
            ih = rng.randint(2, 3)
            x0 = rng.randint(margin, w - margin - iw)
            y0 = rng.randint(aisle, h - aisle - ih - 1)
            for y in range(y0, y0 + ih):
                for x in range(x0, x0 + iw):
                    g[y][x] = WALL
    else:
        for y in range(aisle, h - aisle - 1, aisle + 1):
            for x in range(margin, w - margin):
                if (x - margin) % block >= 4 * aisle:   # cross-aisle gap
                    continue
                g[y][x] = WALL
        if layout == "L":
            for y in range(1, h // 3):
                for x in range(w // 2, w - 1):
                    g[y][x] = WALL

    entrance_x = w // 2
    g[h - 1][entrance_x] = ENTRANCE
    g[h - 2][entrance_x] = FLOOR
    for x in (margin + 2, w // 4, w // 3):
        g[2][x] = CHECKOUT

    rows = ["".join(r) for r in g]
    base = {"name": name or f"synthetic-{layout}-{width_m:g}x{height_m:g}m",
            "cell_size_m": cell_m, "grid": rows, "products": []}
    store = Store.from_dict(base)
    field = WalkDistances(store).field(store.entrances[0])

    candidates = []
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            if g[y][x] != WALL:
                continue
            cell = store.cell_at(x, y)
            access = store.default_access(cell)
            if access is None or field[access] == UNREACHABLE:
                continue
            if rng.random() < fill:
                candidates.append((x, y))

    rng.shuffle(candidates)   # ids carry no location information
    products = []
    for i, (x, y) in enumerate(candidates, start=1):
        short = f"{rng.choice(KINDS)} {rng.choice(SIZES)}"
        products.append({"id": f"P{i:04d}", "short_name": short, "x": x, "y": y})
    base["products"] = products
    return base
