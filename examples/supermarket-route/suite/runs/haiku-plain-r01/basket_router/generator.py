"""Generates synthetic big-box supermarket maps for testing and benchmarking.

Layout: outer walls, a perimeter aisle, shelving bands (2 cells of shelf, 2 cells of
aisle) with cross-aisle gaps, optional random pillars, and products placed on shelf
cells that touch an aisle.
"""

from __future__ import annotations

import random

_BRANDS = ["Alpha", "Nova", "Fresco", "Casa", "Verde", "Oro", "Bio", "Terra", "Dolce", "Sierra"]
_CATEGORIES = [
    "Milk", "Yogurt", "Cheese", "Butter", "Eggs", "Bread", "Rice", "Pasta", "Flour", "Sugar",
    "Salt", "Olive Oil", "Tomato Sauce", "Cereal", "Coffee", "Tea", "Juice", "Water", "Beer",
    "Wine", "Chicken", "Beef", "Ham", "Salmon", "Apples", "Bananas", "Tomatoes", "Potatoes",
    "Onions", "Lettuce", "Carrots", "Soap", "Shampoo", "Toothpaste", "Detergent",
    "Paper Towels", "Chocolate", "Biscuits", "Chips",
]
_SIZES = ["250g", "500g", "1kg", "1L", "2L", "6-pack", "12u", "330ml", "750ml"]


def generate_store(
    width: int = 240,
    height: int = 160,
    n_products: int = 3000,
    cell_size_m: float = 0.5,
    pillars: int = 0,
    seed: int = 1,
) -> dict:
    if width < 12 or height < 12:
        raise ValueError("store must be at least 12x12 cells")
    rng = random.Random(seed)

    grid = [["#"] * width for _ in range(height)]
    for y in range(1, height - 1):
        for x in range(1, width - 1):
            grid[y][x] = "."
    # Shelving bands: rows (2-based) with (y-2) % 4 in (0, 1) are shelves, others aisles.
    for y in range(2, height - 2):
        if (y - 2) % 4 in (0, 1):
            for x in range(1, width - 1):
                grid[y][x] = "#"
    # Cross aisles cut through the shelving bands every 40 columns.
    for x in range(1, width - 1):
        if x % 40 in (20, 21):
            for y in range(2, height - 2):
                grid[y][x] = "."

    entrance = (width // 2, height - 2)
    checkout = (width // 2, 1)
    grid[entrance[1]][entrance[0]] = "E"
    grid[checkout[1]][checkout[0]] = "K"

    # Random 1-cell pillars on aisle cells. Pillars never touch each other, so a
    # 2-wide aisle always stays passable around them.
    placed_pillars: set[tuple[int, int]] = set()
    attempts = 0
    while len(placed_pillars) < pillars and attempts < pillars * 50:
        attempts += 1
        x = rng.randrange(2, width - 2)
        y = rng.randrange(2, height - 2)
        if grid[y][x] != "." or any((x + dx, y + dy) in placed_pillars for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
            continue
        grid[y][x] = "#"
        placed_pillars.add((x, y))

    # Product candidates: shelf cells in the bands that touch a walkable cell.
    def touches_aisle(x: int, y: int) -> bool:
        return any(grid[y + dy][x + dx] != "#" for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))

    candidates = [
        (x, y)
        for y in range(2, height - 2)
        for x in range(1, width - 1)
        if grid[y][x] == "#" and touches_aisle(x, y)
    ]
    if n_products > len(candidates):
        raise ValueError(f"requested {n_products} products but only {len(candidates)} shelf slots exist")

    products = []
    for idx, (x, y) in enumerate(rng.sample(candidates, n_products), 1):
        name = f"{rng.choice(_BRANDS)} {rng.choice(_CATEGORIES)} {rng.choice(_SIZES)}"
        products.append({"id": f"P{idx:05d}", "short_name": name, "x": x, "y": y})

    return {
        "name": f"synthetic-{width}x{height}-{n_products}p",
        "cell_size_m": cell_size_m,
        "layout": ["".join(row) for row in grid],
        "entrance": list(entrance),
        "checkout": list(checkout),
        "products": products,
    }
