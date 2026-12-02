"""Generate supermarket maps of several layout families (test and benchmark data)."""
import random

FAMILIES = ("aisles", "hall", "islands", "maze", "ring", "random")

HAND_MAP = """GRID
#######
S.....E
#######
PRODUCTS
P1|milk|5|0
P2|bread|1|2
P3|eggs|3|0
"""
HAND_LIST = "P1:milk\nP2:bread\nP3:eggs\n"


def _maze(w, h, rng):
    g = [["#"] * w for _ in range(h)]
    g[1][1] = "."
    stack = [(1, 1)]
    while stack:
        x, y = stack[-1]
        nbrs = []
        for dx, dy in ((2, 0), (-2, 0), (0, 2), (0, -2)):
            nx, ny = x + dx, y + dy
            if 1 <= nx < w - 1 and 1 <= ny < h - 1 and g[ny][nx] == "#":
                nbrs.append((nx, ny, x + dx // 2, y + dy // 2))
        if not nbrs:
            stack.pop()
            continue
        nx, ny, mx, my = rng.choice(nbrs)
        g[my][mx] = "."
        g[ny][nx] = "."
        stack.append((nx, ny))
    return g


def _grid(family, w, h, rng):
    if family == "aisles":
        return [["#" if (x % 3 == 2 and 2 <= y <= h - 3) else "." for x in range(w)]
                for y in range(h)]
    if family == "hall":
        return [["#" if rng.random() < 0.06 else "." for x in range(w)] for y in range(h)]
    if family == "islands":
        return [["#" if (x % 6 in (2, 3, 4) and y % 6 in (2, 3, 4)) else "." for x in range(w)]
                for y in range(h)]
    if family == "ring":
        return [["#" if (4 <= x < w - 4 and 4 <= y < h - 4) else "." for x in range(w)]
                for y in range(h)]
    if family == "random":
        return [["#" if rng.random() < 0.25 else "." for x in range(w)] for y in range(h)]
    if family == "maze":
        return _maze(w, h, rng)
    raise ValueError(f"unknown family {family!r}")


def _flood(g, start):
    """Flat indices reachable from start over non-wall cells."""
    h = len(g)
    w = len(g[0])
    seen = {start}
    stack = [start]
    while stack:
        i = stack.pop()
        x, y = i % w, i // w
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h and g[ny][nx] != "#":
                j = ny * w + nx
                if j not in seen:
                    seen.add(j)
                    stack.append(j)
    return seen


def make_map(family, w, h, seed, n_products):
    """Return (map_text, items) where items is a list of (pid, name)."""
    rng = random.Random(seed)
    if family == "maze":
        w |= 1
        h |= 1
    s0 = (1 * w + 1) if family == "maze" else 0
    while True:  # random layouts may box S in; draw again until S has room
        g = _grid(family, w, h, rng)
        g[s0 // w][s0 % w] = "."
        reach = _flood(g, s0)
        if len(reach) >= 10:
            break
    cells = sorted(reach)
    e = rng.choice([c for c in cells if c != s0])
    g[s0 // w][s0 % w] = "S"
    g[e // w][e % w] = "E"

    aisle = sorted(reach)
    shelves = set()
    for c in aisle:
        x, y = c % w, c // w
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h and g[ny][nx] == "#":
                shelves.add(ny * w + nx)
    shelves = sorted(shelves)

    items = []
    prods = []
    for i in range(n_products):
        pool = shelves if (shelves and rng.random() < 0.5) else aisle
        c = rng.choice(pool)
        pid = f"P{i:03d}"
        name = f"item{i}"
        items.append((pid, name))
        prods.append(f"{pid}|{name}|{c % w}|{c // w}")
    rows = ["".join(r) for r in g]
    text = "\n".join(["GRID"] + rows + ["PRODUCTS"] + prods) + "\n"
    return text, items


def random_list(items, k, seed):
    rng = random.Random(seed)
    picked = rng.sample(items, min(k, len(items)))
    return "\n".join(f"{pid}:{name}" for pid, name in picked) + "\n"
