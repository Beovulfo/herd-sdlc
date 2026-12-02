"""Synthetic supermarkets (several very different layouts) and shopping lists, for demos,
tests and benchmarks."""
from __future__ import annotations
import random
from .grid import StoreMap, Product

WORDS = ("Milk Bread Eggs Butter Cheese Yogurt Apples Bananas Oranges Tomatoes Potatoes Onions "
         "Carrots Lettuce Chicken Beef Pork Salmon Tuna Rice Pasta Flour Sugar Salt Coffee Tea "
         "Cereal Jam Honey Juice Water Soda Beer Wine Chips Cookies Chocolate Soap Shampoo "
         "Toothpaste Tissues Detergent Sponge Foil Batteries Oil Vinegar Ketchup Mustard Beans "
         "Soup Pizza Icecream Nuts Olives Pickles Spinach Garlic Lemons Grapes").split()


def _blank(w, h):
    g = [["."] * w for _ in range(h)]
    for x in range(w):
        g[0][x] = g[h - 1][x] = "#"
    for y in range(h):
        g[y][0] = g[y][w - 1] = "#"
    return g


def _free(g, x0, y0, x1, y1, pad):
    h, w = len(g), len(g[0])
    for y in range(max(1, y0 - pad), min(h - 1, y1 + pad + 1)):
        for x in range(max(1, x0 - pad), min(w - 1, x1 + pad + 1)):
            if g[y][x] != ".":
                return False
    return True


def _fill(g, x0, y0, x1, y1):
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            g[y][x] = "#"


def _aisles(g, rng):
    h, w = len(g), len(g[0])
    x = 3
    while x + 2 <= w - 3:
        y = 2
        while y < h - 6:
            y2 = min(y + rng.randint(8, 14), h - 5)
            _fill(g, x, y, x + 1, y2 - 1)
            y = y2 + 2                        # cross-aisle
        x += 4


def _islands(g, rng):
    h, w = len(g), len(g[0])
    _fill(g, 1, 1, w - 2, 1)                  # back wall shelving
    _fill(g, 1, 2, 1, h - 7)
    _fill(g, w - 2, 2, w - 2, h - 7)
    for _ in range(w * h // 6):
        L = rng.randint(4, 14)
        a, b = (2, L) if rng.random() < .5 else (L, 2)
        x0, y0 = rng.randint(3, max(3, w - 4 - a)), rng.randint(3, max(3, h - 7 - b))
        if x0 + a < w - 3 and y0 + b < h - 5 and _free(g, x0, y0, x0 + a - 1, y0 + b - 1, 2):
            _fill(g, x0, y0, x0 + a - 1, y0 + b - 1)


def _random(g, rng):
    h, w = len(g), len(g[0])
    for _ in range(w * h // 4):
        a, b = rng.randint(1, 4), rng.randint(1, 10)
        if rng.random() < .5:
            a, b = b, a
        x0, y0 = rng.randint(2, max(2, w - 3 - a)), rng.randint(2, max(2, h - 6 - b))
        if x0 + a < w - 2 and y0 + b < h - 4 and _free(g, x0, y0, x0 + a - 1, y0 + b - 1, 1):
            _fill(g, x0, y0, x0 + a - 1, y0 + b - 1)


LAYOUTS = {"aisles": _aisles, "islands": _islands, "random": _random}


def generate_store(layout="aisles", width=60, height=40, n_products=200, seed=0, cell_m=1.0):
    rng = random.Random(seed)
    g = _blank(width, height)
    LAYOUTS[layout](g, rng)
    sx, sy, cx, cy = 1, height - 2, width - 2, height - 2
    g[sy][sx], g[cy][cx] = "S", "C"
    rows = ["".join(r) for r in g]
    store = StoreMap(rows, [], f"{layout}-{width}x{height}-s{seed}", cell_m)
    reach = store.reachable()
    for y in range(height):            # seal off unreachable pockets
        for x in range(width):
            if g[y][x] == "." and store.cell(x, y) not in reach:
                g[y][x] = "#"
    rows = ["".join(r) for r in g]
    store = StoreMap(rows, [], f"{layout}-{width}x{height}-s{seed}", cell_m)
    reach = store.reachable()
    shelves = [(x, y) for y in range(1, height - 1) for x in range(1, width - 1)
               if g[y][x] == "#" and any(store.cell(x, y) + o in reach
                                         for o in (1, -1, store.S, -store.S))]
    rng.shuffle(shelves)
    prods = []
    for k, (x, y) in enumerate(shelves[:n_products]):
        base = WORDS[k % len(WORDS)]
        prods.append(Product(f"P{k + 1:05d}", base if k < len(WORDS) else f"{base} {k // len(WORDS) + 1}", x, y))
    return StoreMap(rows, prods, store.name, cell_m)


def random_list(store, n, seed=0):
    rng = random.Random(seed)
    ids = rng.sample(sorted(store.products), min(n, len(store.products)))
    return [(i, store.products[i].name) for i in ids]   # random = unsorted, like a real list
