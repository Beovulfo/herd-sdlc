"""Random supermarket generator for benchmarks and demos.

Produces shelf bands (2 cells thick) separated by 4-cell aisles, with random
cross-aisle gaps, a few free-standing pillars, an entrance and a checkout on
the bottom edge, and products placed on shelf cells.
"""
from __future__ import annotations

import random
from collections import deque

from .store import Product, Store

WORDS = [
    "Milk", "Bread", "Eggs", "Pasta", "Rice", "Tomato", "Olive oil", "Apples",
    "Coffee", "Yogurt", "Cereal", "Juice", "Chocolate", "Cheese", "Ham", "Butter",
    "Water", "Beer", "Wine", "Lettuce", "Carrots", "Potatoes", "Onions", "Soap",
    "Shampoo", "Detergent", "Tea", "Sugar", "Flour", "Honey",
]
SIZES = ["250g", "500g", "1L", "1kg", "6-pack"]


def _reachable(store: Store) -> set[tuple[int, int]]:
    start = store.entrance
    seen = {start}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if store.is_walkable(nx, ny) and (nx, ny) not in seen:
                seen.add((nx, ny))
                queue.append((nx, ny))
    return seen


def random_store(
    seed: int,
    width_m: float = 60.0,
    height_m: float = 40.0,
    cell_size_m: float = 0.5,
    shelf_fill: float = 0.35,
    pillars: int = 8,
) -> Store:
    rng = random.Random(seed)
    w = max(12, round(width_m / cell_size_m))
    h = max(12, round(height_m / cell_size_m))
    grid = [["."] * w for _ in range(h)]

    shelf_cells: list[tuple[int, int]] = []
    x0, x1 = 2, w - 3
    band_y = 3
    while band_y + 1 <= h - 4:
        x = x0
        while x <= x1:
            end = min(x + rng.randint(6, 16) - 1, x1)
            for xx in range(x, end + 1):
                for yy in (band_y, band_y + 1):
                    grid[yy][xx] = "#"
                    shelf_cells.append((xx, yy))
            x = end + 1 + rng.randint(2, 4)  # cross-aisle gap
        band_y += 6

    for _ in range(pillars):
        x, y = rng.randint(2, w - 3), rng.randint(2, h - 3)
        grid[y][x] = "#"

    grid[h - 1][2] = "E"
    grid[h - 1][w - 3] = "C"

    products: list[Product] = []
    for x, y in shelf_cells:
        if rng.random() < shelf_fill:
            pid = f"P{len(products) + 1:04d}"
            name = f"{rng.choice(WORDS)} {rng.choice(SIZES)}"
            products.append(Product(pid, name, x, y))

    layout = ["".join(row) for row in grid]
    name = f"random-{seed}-{width_m:g}x{height_m:g}m"
    store = Store(name, cell_size_m, layout, products)

    # Keep only products that a customer can actually reach.
    reach = _reachable(store)
    kept = []
    for p in products:
        try:
            if store.pick_point(p) in reach:
                kept.append(p)
        except ValueError:
            continue
    return Store(name, cell_size_m, layout, kept)


def random_order(store: Store, rng: random.Random, n_items: int) -> list[str]:
    """Random customer list as 'id:short name' strings."""
    picks = rng.sample(list(store.products.values()), n_items)
    return [f"{p.id}:{p.name}" for p in picks]
