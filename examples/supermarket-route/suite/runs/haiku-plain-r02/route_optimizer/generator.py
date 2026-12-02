"""Synthetic supermarket generator for testing and benchmarking.

Produces shelf-and-aisle layouts with random pillars/islands, an entrance on
the bottom edge and a checkout on the top edge, and a product on every shelf
face. Layouts that leave any product unreachable are rejected and regenerated.
"""

from __future__ import annotations

import random

from .planner import bfs_distances
from .store import CHECKOUT, ENTRANCE, NEIGHBOUR_OFFSETS, OBSTACLE, Product, Store

CATEGORIES = [
    "Milk", "Yogurt", "Cheese", "Bread", "Pasta", "Rice", "Juice", "Water", "Cereal",
    "Coffee", "Tea", "Soup", "Tomato Sauce", "Olive Oil", "Salt", "Sugar", "Flour",
    "Eggs", "Apples", "Bananas", "Chicken", "Beef", "Butter", "Honey", "Chocolate",
]
VARIANTS = ["500g", "1L", "250g", "6-pack", "Organic", "Light", "Family", "Mini"]
MARGIN = 2


def _layout(width, height, rng, shelf_len, shelf_thickness, aisle_width, island_density, cell_size_m, name):
    grid = [["."] * width for _ in range(height)]
    y = MARGIN
    while y + shelf_thickness <= height - MARGIN:
        x = MARGIN
        while x + shelf_len <= width - MARGIN:
            for yy in range(y, y + shelf_thickness):
                for xx in range(x, x + shelf_len):
                    grid[yy][xx] = OBSTACLE
            x += shelf_len + aisle_width
        y += shelf_thickness + aisle_width

    for _ in range(int(width * height * island_density / 4)):
        x = rng.randrange(MARGIN, width - MARGIN - 1)
        y = rng.randrange(MARGIN, height - MARGIN - 1)
        if all(grid[y + dy][x + dx] == "." for dy in (0, 1) for dx in (0, 1)):
            for dy in (0, 1):
                for dx in (0, 1):
                    grid[y + dy][x + dx] = OBSTACLE

    products = []
    for y in range(height):
        for x in range(width):
            if grid[y][x] != OBSTACLE:
                continue
            touches_aisle = any(
                0 <= x + dx < width and 0 <= y + dy < height and grid[y + dy][x + dx] != OBSTACLE
                for dx, dy in NEIGHBOUR_OFFSETS
            )
            if touches_aisle:
                pid = f"P{len(products) + 1:05d}"
                name_ = f"{rng.choice(CATEGORIES)} {rng.choice(VARIANTS)}"
                products.append({"id": pid, "short_name": name_, "x": x, "y": y})

    grid[height - 1][width // 2] = ENTRANCE
    grid[0][rng.randrange(width)] = CHECKOUT
    return {
        "name": name,
        "cell_size_m": cell_size_m,
        "grid": ["".join(row) for row in grid],
        "products": products,
    }


def _fully_reachable(store: Store) -> bool:
    dist = bfs_distances(store, [store.entrance])
    if dist[store.checkout] < 0:
        return False
    return all(
        any(dist[c] >= 0 for c in store.access_cells(pid)) for pid in store.products
    )


def generate_store(
    width: int = 120,
    height: int = 80,
    seed: int = 1,
    shelf_len: int = 12,
    shelf_thickness: int = 2,
    aisle_width: int = 3,
    island_density: float = 0.02,
    cell_size_m: float = 0.5,
    name: str | None = None,
    max_tries: int = 50,
) -> dict:
    """Return a store map as a JSON-serialisable dict."""
    if width < 10 or height < 10:
        raise ValueError("store must be at least 10x10 cells")
    for attempt in range(max_tries):
        rng = random.Random(seed + attempt)
        data = _layout(
            width, height, rng, shelf_len, shelf_thickness, aisle_width, island_density,
            cell_size_m, name or f"synthetic-{width}x{height}-seed{seed}",
        )
        if _fully_reachable(Store.from_dict(data)):
            return data
    raise RuntimeError("could not generate a fully connected layout; try other parameters")


def random_basket(store: Store, size: int, rng: random.Random) -> list[Product]:
    """Sample ``size`` distinct products from the store, in a random (customer) order."""
    pool = list(store.products.values())
    if size > len(pool):
        raise ValueError(f"basket size {size} exceeds the {len(pool)} products in the store")
    return rng.sample(pool, size)
