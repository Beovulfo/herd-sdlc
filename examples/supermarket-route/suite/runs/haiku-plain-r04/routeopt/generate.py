"""Synthetic supermarket generator, used for demos and benchmarks.

Produces the same JSON format the planner reads. Layouts combine:
  - long shelf bars with cross-aisle gaps,
  - free-standing islands (fridges, promo stands) with products on every face,
  - random pillars.
Products are placed on fixture cells. Only products reachable from the
entrance are kept.
"""

from __future__ import annotations

import random

from .store import Store

_BASE = [
    "Milk", "Bread", "Eggs", "Butter", "Yogurt", "Cheese", "Rice", "Pasta", "Flour", "Sugar",
    "Salt", "Olive Oil", "Tomatoes", "Onions", "Potatoes", "Carrots", "Apples", "Bananas",
    "Oranges", "Lettuce", "Spinach", "Chicken", "Beef", "Pork", "Salmon", "Tuna", "Ham",
    "Coffee", "Tea", "Cereal", "Oats", "Honey", "Jam", "Peanut Butter", "Chocolate", "Biscuits",
    "Crisps", "Water", "Orange Juice", "Cola", "Beer", "Wine", "Detergent", "Soap", "Shampoo",
    "Toothpaste", "Tissues", "Bin Bags", "Foil", "Cling Film", "Dog Food", "Cat Food",
]
_SIZE = ["", " 500g", " 1L", " 2L", " 250g", " x6", " Family"]


def _short_names(n: int, rng: random.Random) -> list[str]:
    names = []
    for i in range(n):
        names.append(f"{_BASE[i % len(_BASE)]}{_SIZE[(i // len(_BASE)) % len(_SIZE)]}")
    rng.shuffle(names)
    return names


def generate_store(
    seed: int = 1,
    width: int = 60,
    height: int = 40,
    n_products: int = 200,
    gap_every: int = 14,
    islands: int = 6,
    pillars: int = 12,
    name: str | None = None,
) -> dict:
    if width < 12 or height < 10:
        raise ValueError("store too small (min 12 x 10)")
    rng = random.Random(seed)
    grid = [["#"] * width for _ in range(height)]
    for r in range(1, height - 1):
        for c in range(1, width - 1):
            grid[r][c] = "."

    # Shelf bars every 3 rows, with cross-aisle gaps.
    for r in range(2, height - 2, 3):
        offset = rng.randrange(0, gap_every)
        for c in range(2, width - 2):
            grid[r][c] = "#"
        for c in range(2 + offset, width - 2, gap_every):
            grid[r][c] = "."

    # Free-standing islands: 2-3 cells thick, 4-10 long.
    for _ in range(islands):
        h = rng.choice([2, 3])
        w = rng.randint(4, 10)
        r0 = rng.randrange(3, max(4, height - h - 3))
        c0 = rng.randrange(4, max(5, width - w - 4))
        for r in range(r0, r0 + h):
            for c in range(c0, c0 + w):
                grid[r][c] = "#"

    # Pillars.
    for _ in range(pillars):
        r = rng.randrange(2, height - 2)
        c = rng.randrange(2, width - 2)
        grid[r][c] = "#"

    # Entrance (bottom wall) and checkout (right wall).
    entrance = (height - 1, width // 2)
    checkout = (height // 2, width - 1)
    grid[entrance[0]][entrance[1]] = "S"
    grid[checkout[0]][checkout[1]] = "C"

    layout = ["".join(row) for row in grid]
    store_tmp = Store("tmp", layout, 0.5, entrance, [], checkout)
    reachable = store_tmp.reachable_from(entrance)

    # Fixture cells: any blocked interior cell touching walkable floor.
    fixtures = []
    for r in range(1, height - 1):
        for c in range(1, width - 1):
            if grid[r][c] == "#" and any(
                (r + dr, c + dc) in reachable for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1))
            ):
                fixtures.append((r, c))
    rng.shuffle(fixtures)

    names = _short_names(n_products, rng)
    products = []
    for cell in fixtures:
        if len(products) >= n_products:
            break
        products.append({
            "id": f"P{len(products) + 1:04d}",
            "name": names[len(products)],
            "row": cell[0],
            "col": cell[1],
        })

    return {
        "name": name or f"synthetic-{width}x{height}-seed{seed}",
        "cell_size_m": 0.5,
        "layout": layout,
        "products": products,
    }


def random_shopping_list(store: Store, k: int, rng: random.Random) -> list[str]:
    """Pick k distinct products uniformly at random, in random (customer) order."""
    ids = list(store.products)
    k = min(k, len(ids))
    return rng.sample(ids, k)
