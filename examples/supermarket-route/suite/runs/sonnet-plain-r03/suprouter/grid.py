"""Store map model: a grid of walkable / blocked cells with products on shelves.

Map JSON format
---------------
{
  "name": "My store", "cell_size_m": 1.0,
  "layout": ["#####", "#S.C#", ...],     # '#' wall/shelf, '.' floor, 'S' entrance, 'C' checkout
  "products": [{"id": "P0001", "name": "Milk", "x": 3, "y": 2}, ...]
}
A product sits on a shelf cell ('#') or on a floor cell; the picker takes it from any
walkable 4-neighbour cell (or the cell itself). Any number of 'S' / 'C' cells is allowed.
The layout can be anything: aisles, islands, irregular rooms, multiple floors' worth of
rooms joined by corridors... the router only needs walkable-cell connectivity.
"""
from __future__ import annotations
import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    x: int
    y: int


class MapError(ValueError):
    pass


class StoreMap:
    def __init__(self, rows, products, name="store", cell_m=1.0):
        if not rows:
            raise MapError("empty layout")
        self.name, self.cell_m = name, float(cell_m)
        self.H = len(rows)
        self.W = max(len(r) for r in rows)
        rows = [r.ljust(self.W, "#") for r in rows]
        self.rows = rows
        self.S = self.W + 2  # padded stride: a blocked frame removes bounds checks
        self.blocked = bytearray([1]) * (self.S * (self.H + 2))
        self.starts, self.ends = [], []
        for y, r in enumerate(rows):
            for x, ch in enumerate(r):
                if ch == "#":
                    continue
                if ch not in ".SC ":
                    raise MapError(f"unknown map char {ch!r} at ({x},{y})")
                i = self.cell(x, y)
                self.blocked[i] = 0
                if ch == "S":
                    self.starts.append(i)
                elif ch == "C":
                    self.ends.append(i)
        if not self.starts:
            raise MapError("map has no entrance 'S'")
        if not self.ends:
            self.ends = list(self.starts)  # no checkout: finish where you started
        self.products = {}
        for p in products:
            if not (0 <= p.x < self.W and 0 <= p.y < self.H):
                raise MapError(f"product {p.id} outside map at ({p.x},{p.y})")
            if p.id in self.products:
                raise MapError(f"duplicate product id {p.id}")
            self.products[p.id] = p
        self._reach = None

    # ---- coordinates -------------------------------------------------
    def cell(self, x, y):
        return (y + 1) * self.S + x + 1

    def xy(self, i):
        return i % self.S - 1, i // self.S - 1

    # ---- graph ---------------------------------------------------------
    def bfs(self, src, targets=None):
        """Distance field (in cells) from src; -1 = unreached. Stops early once all
        `targets` are reached (the field is then exact for every cell nearer than that)."""
        dist = [-1] * len(self.blocked)
        dist[src] = 0
        q = [src]
        remaining = set(targets) if targets else None
        if remaining:
            remaining.discard(src)
            if not remaining:
                return dist
        blocked, S = self.blocked, self.S
        offs = (1, -1, S, -S)
        qi = 0
        while qi < len(q):
            u = q[qi]
            qi += 1
            d = dist[u] + 1
            for o in offs:
                v = u + o
                if dist[v] < 0 and not blocked[v]:
                    dist[v] = d
                    q.append(v)
                    if remaining is not None and v in remaining:
                        remaining.discard(v)
                        if not remaining:
                            return dist
        return dist

    def reachable(self):
        if self._reach is None:
            d = self.bfs(self.starts[0])
            self._reach = {i for i, v in enumerate(d) if v >= 0}
        return self._reach

    def access_cells(self, pid):
        """Walkable cells from which product `pid` can be picked."""
        p = self.products[pid]
        i = self.cell(p.x, p.y)
        cands = [i] if not self.blocked[i] else [
            i + o for o in (1, -1, self.S, -self.S) if not self.blocked[i + o]]
        reach = self.reachable()
        cands = [c for c in cands if c in reach]
        if not cands:
            raise MapError(f"product {pid} ({p.name}) is not reachable from the entrance")
        return cands

    def path(self, src, dst):
        """One shortest walkable path src..dst (inclusive), preferring straight lines."""
        dist = self.bfs(dst, [src])
        if dist[src] < 0:
            raise MapError("no path")
        out, u, prev = [src], src, None
        offs = (1, -1, self.S, -self.S)
        while u != dst:
            d = dist[u]
            order = ([prev] if prev else []) + [o for o in offs if o != prev]
            for o in order:
                v = u + o
                if dist[v] == d - 1:
                    out.append(v)
                    u, prev = v, o
                    break
        return out

    def render(self, marks=None):
        """ASCII picture; `marks` maps cell index -> single char."""
        marks = marks or {}
        lines = []
        for y in range(self.H):
            lines.append("".join(marks.get(self.cell(x, y), self.rows[y][x])
                                 for x in range(self.W)))
        return "\n".join(lines)

    def to_json(self):
        return {"name": self.name, "cell_size_m": self.cell_m, "layout": self.rows,
                "products": [vars(p) for p in self.products.values()]}


def load_map(path):
    with open(path) as f:
        d = json.load(f)
    prods = [Product(str(p["id"]), p.get("name", str(p["id"])), int(p["x"]), int(p["y"]))
             for p in d["products"]]
    return StoreMap(d["layout"], prods, d.get("name", "store"), d.get("cell_size_m", 1.0))


def parse_shopping_list(text, store=None):
    """Lines of 'id:short name' (name optional, '#' comments allowed) -> [(id, name)].
    Duplicates are merged. If `store` is given, unknown ids raise MapError."""
    out, seen = [], set()
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        pid, _, name = line.partition(":")
        pid, name = pid.strip(), name.strip()
        if pid in seen:
            continue
        seen.add(pid)
        out.append((pid, name))
    if store is not None:
        missing = [pid for pid, _ in out if pid not in store.products]
        if missing:
            raise MapError("products not found in map: " + ", ".join(missing))
    return out
