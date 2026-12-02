"""Generate a synthetic large supermarket map (for demos and benchmarks).

Layout: outer walls, a band of shelving bars separated by aisles, a few
cross-aisles, a central fixture block, entrance at the bottom-left and the
packing point at the bottom-right. Every shelf cell holds one product.
"""
from __future__ import annotations

import json
import random

_ITEMS = [
    "MILK", "BREAD", "EGGS", "BUTTER", "YOGURT", "CHEESE", "RICE", "PASTA", "FLOUR",
    "SUGAR", "COFFEE", "TEA", "JUICE", "WATER", "CEREAL", "HONEY", "JAM", "TOMATO",
    "ONION", "APPLE", "BANANA", "LETTUCE", "CARROT", "POTATO", "CHICKEN", "BEEF",
    "SALMON", "HAM", "SOAP", "SHAMPOO", "DETERGENT", "TISSUE", "CHOCOLATE", "BISCUIT",
]
_BRANDS = ["NOVA", "VERDE", "ALPINA", "COSTA", "RIO", "LUNA", "AURA", "MAPLE", "SOLE", "TERRA"]
_SIZES = ["250G", "500G", "1KG", "1L", "2L", "6PK", "12PK", "XL"]


def generate_store(
    width_m: float = 100.0,
    height_m: float = 70.0,
    cell_size_m: float = 0.5,
    seed: int = 1,
    name: str | None = None,
) -> dict:
    rng = random.Random(seed)
    W = int(round(width_m / cell_size_m))
    H = int(round(height_m / cell_size_m))
    grid = [["." for _ in range(W)] for _ in range(H)]

    for x in range(W):
        grid[0][x] = grid[H - 1][x] = "#"
    for y in range(H):
        grid[y][0] = grid[y][W - 1] = "#"

    # Central fixture block (e.g. bakery island), no products on it.
    cx0, cx1 = W // 2 - 6, W // 2 + 6
    cy0, cy1 = H // 2 - 2, H // 2 + 1
    for yy in range(cy0, cy1 + 1):
        for xx in range(cx0, cx1 + 1):
            grid[yy][xx] = "#"

    # Shelving bars: horizontal 1-cell-thick fixtures, aisles between them,
    # with cross-aisles every ~40 cells.
    cross_every = 40
    products: list[dict] = []
    pid = 0
    y = 4
    while y < H - 6:
        x = 3
        while x < W - 3:
            if x % cross_every < 2 and x > 2:  # cross-aisle gap
                x += 2
                continue
            run = rng.randint(10, 16)
            end = min(x + run, W - 3)
            for xx in range(x, end):
                if xx % cross_every < 2 or grid[y][xx] == "#":
                    break
                grid[y][xx] = "#"
                pid += 1
                brand = rng.choice(_BRANDS)
                item = rng.choice(_ITEMS)
                size = rng.choice(_SIZES)
                products.append(
                    {
                        "id": f"SKU-{pid:05d}",
                        "short_name": f"{brand} {item} {size}",
                        "x": xx,
                        "y": y,
                    }
                )
            x = end + rng.randint(2, 3)
        y += 4

    entrance = (2, H - 3)
    packing = (W - 3, H - 3)
    grid[entrance[1]][entrance[0]] = "S"
    grid[packing[1]][packing[0]] = "P"

    data = {
        "name": name or f"Synthetic supermarket {width_m:.0f}x{height_m:.0f} m",
        "cell_size_m": cell_size_m,
        "grid": ["".join(row) for row in grid],
        "products": products,
        "entrance": list(entrance),
        "packing_point": list(packing),
    }
    return data


def make_and_write(path: str, **kwargs) -> dict:
    data = generate_store(**kwargs)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    return data
