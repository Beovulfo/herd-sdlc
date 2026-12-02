"""Store map, products and shopping-list parsing.

Map file (JSON)::

    {
      "name": "My store",
      "cell_size_m": 1.0,
      "layout": ["#######", "#S...E#", "#.##..#", "#######"],
      "products": [{"id": "P1", "name": "Milk", "x": 2, "y": 2},
                   {"id": "P2", "name": "Eggs", "locations": [[2, 2], [3, 2]]}]
    }

Layout characters: ``#`` (or any other character that is not listed below) is
an obstacle (shelf, wall, fridge...), ``.`` is walkable floor, ``S`` is the
start (store entrance / where the picker begins) and ``E`` is the end (packing
station / handover point). ``start``/``end`` may alternatively be given as
``[x, y]`` in the JSON. A product's location can be an obstacle cell (a shelf:
the picker stands on an adjacent walkable cell) or a walkable cell.
"""
from __future__ import annotations

import json
from array import array
from dataclasses import dataclass, field

WALKABLE = ".SE"


@dataclass
class Product:
    id: str
    name: str
    locations: list  # list of (x, y)


@dataclass
class Store:
    name: str
    rows: list
    start: tuple
    end: tuple
    products: dict = field(default_factory=dict)
    cell_size_m: float = 1.0

    @property
    def width(self):
        return len(self.rows[0])

    @property
    def height(self):
        return len(self.rows)

    # ---- (de)serialisation -------------------------------------------------
    @classmethod
    def from_dict(cls, d):
        rows = list(d["layout"])
        if not rows or len({len(r) for r in rows}) != 1:
            raise ValueError("layout must be a non-empty list of equal-length rows")
        start, end = d.get("start"), d.get("end")
        for y, r in enumerate(rows):
            for x, ch in enumerate(r):
                if ch == "S" and start is None:
                    start = (x, y)
                if ch == "E" and end is None:
                    end = (x, y)
        if start is None or end is None:
            raise ValueError("map needs a start (S) and an end (E)")
        # normalise: S/E markers become explicit, rows keep '.' for floor
        rows = [r.replace("S", ".").replace("E", ".") for r in rows]
        products = {}
        for p in d["products"]:
            locs = p.get("locations") or [[p["x"], p["y"]]]
            pid = str(p["id"])
            if pid in products:
                raise ValueError(f"duplicate product id {pid}")
            products[pid] = Product(pid, str(p["name"]), [tuple(l) for l in locs])
        return cls(d.get("name", "store"), rows, tuple(start), tuple(end),
                   products, float(d.get("cell_size_m", 1.0)))

    def to_dict(self):
        rows = [list(r) for r in self.rows]
        return {
            "name": self.name,
            "cell_size_m": self.cell_size_m,
            "start": list(self.start),
            "end": list(self.end),
            "layout": ["".join(r) for r in rows],
            "products": [
                {"id": p.id, "name": p.name,
                 **({"x": p.locations[0][0], "y": p.locations[0][1]} if len(p.locations) == 1
                    else {"locations": [list(l) for l in p.locations]})}
                for p in self.products.values()],
        }

    @classmethod
    def load(cls, path):
        with open(path) as f:
            return cls.from_dict(json.load(f))

    def save(self, path):
        with open(path, "w") as f:
            json.dump(self.to_dict(), f)


def parse_shopping_list(text, store=None):
    """Parse ``id:short name`` lines (blank lines / ``#`` comments ignored).

    Products are matched by id (the name is informational). Unknown ids raise.
    Returns a list of product ids in the order given, duplicates removed.
    """
    ids, seen = [], set()
    for ln, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        pid, _, name = line.partition(":")
        pid, name = pid.strip(), name.strip()
        if store is not None:
            if pid not in store.products:
                raise ValueError(f"line {ln}: unknown product id {pid!r}")
            real = store.products[pid].name
            if name and name.lower() != real.lower():
                print(f"warning: line {ln}: list says {name!r}, map says {real!r} for {pid}")
        if pid not in seen:
            seen.add(pid)
            ids.append(pid)
    return ids


class Grid:
    """Padded flat 4-connected grid for fast BFS. Cell index = (y+1)*W2 + (x+1)."""

    def __init__(self, store):
        self.w, self.h = store.width, store.height
        self.w2 = self.w + 2
        self.walk = bytearray((self.w + 2) * (self.h + 2))
        for y, row in enumerate(store.rows):
            for x, ch in enumerate(row):
                if ch == ".":
                    self.walk[self.idx(x, y)] = 1
        for x, y in (store.start, store.end):
            self.walk[self.idx(x, y)] = 1

    def idx(self, x, y):
        return (y + 1) * self.w2 + x + 1

    def xy(self, i):
        return i % self.w2 - 1, i // self.w2 - 1

    def inside(self, x, y):
        return 0 <= x < self.w and 0 <= y < self.h

    def access_cells(self, x, y):
        """Walkable cells from which the item at (x, y) can be picked."""
        if not self.inside(x, y):
            return []
        i = self.idx(x, y)
        if self.walk[i]:
            return [i]
        w2 = self.w2
        return [n for n in (i - 1, i + 1, i - w2, i + w2) if self.walk[n]]

    def bfs(self, src, targets=()):
        """Distances (in steps) from src; stops early once all targets are reached."""
        dist = array("i", [-1]) * len(self.walk)
        dist[src] = 0
        frontier, d, walk, w2 = [src], 0, self.walk, self.w2
        pending = {t for t in targets if t != src}
        while frontier and (pending or not targets):
            d += 1
            nxt = []
            for c in frontier:
                for n in (c - 1, c + 1, c - w2, c + w2):
                    if walk[n] and dist[n] < 0:
                        dist[n] = d
                        nxt.append(n)
            frontier = nxt
            if targets:
                pending = {t for t in pending if dist[t] < 0}
        return dist

    def shortest_path(self, a, b):
        """Cells from a (exclusive) to b (inclusive) along a shortest path."""
        if a == b:
            return []
        dist = self.bfs(a, (b,))
        if dist[b] < 0:
            raise ValueError("unreachable")
        path, c, w2 = [], b, self.w2
        while c != a:
            path.append(c)
            for n in (c - 1, c + 1, c - w2, c + w2):
                if self.walk[n] and dist[n] == dist[c] - 1:
                    c = n
                    break
        path.reverse()
        return path
