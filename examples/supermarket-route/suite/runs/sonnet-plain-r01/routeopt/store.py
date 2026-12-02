"""Store map model: grid layout, product locations, shopping-list parsing, BFS."""
from __future__ import annotations

import json
import re
from array import array
from dataclasses import dataclass

WALL, SHELF, FLOOR, ENTRANCE, CHECKOUT = "#", "S", ".", "E", "K"
WALKABLE = {FLOOR, ENTRANCE, CHECKOUT}


class MapError(ValueError):
    pass


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    x: int
    y: int


class StoreMap:
    """A supermarket as a grid. '#' wall, 'S' shelf, '.' floor, 'E' entrance
    (route start), 'K' checkout/packing (route end). Products sit on a cell
    (normally a shelf) and are picked from any adjacent walkable cell."""

    def __init__(self, grid, products, name="store", cell_size_m=1.0):
        if not grid:
            raise MapError("empty grid")
        w = max(len(r) for r in grid)
        self.grid = [r.ljust(w, WALL) for r in grid]
        self.h, self.w = len(self.grid), w
        self.name, self.cell_size_m = name, float(cell_size_m)
        self.W = w + 2  # padded with a wall border -> no bounds checks in BFS
        self.size = (self.h + 2) * self.W
        self.offsets = (1, -1, self.W, -self.W)
        self.walk = bytearray(self.size)
        starts, ends = [], []
        for y, row in enumerate(self.grid):
            for x, ch in enumerate(row):
                if ch in WALKABLE:
                    self.walk[self.idx(x, y)] = 1
                if ch == ENTRANCE:
                    starts.append(self.idx(x, y))
                elif ch == CHECKOUT:
                    ends.append(self.idx(x, y))
        if not starts:
            raise MapError("map has no entrance 'E'")
        self.start = starts[0]
        self.end = ends[0] if ends else self.start
        self.products: dict[str, Product] = {}
        for p in products:
            if p.id in self.products:
                raise MapError(f"duplicate product id {p.id}")
            if not (0 <= p.x < w and 0 <= p.y < self.h):
                raise MapError(f"product {p.id} outside the map")
            self.products[p.id] = p
        self._reach = None

    # -- coordinates -------------------------------------------------------
    def idx(self, x, y):
        return (y + 1) * self.W + x + 1

    def xy(self, i):
        return i % self.W - 1, i // self.W - 1

    # -- graph -------------------------------------------------------------
    def bfs(self, sources, targets=None, parents=False):
        """Multi-source BFS (4-connected, unit steps). Stops early once every
        cell in `targets` has been reached. Returns (dist, parent|None)."""
        dist = array("i", [-1]) * self.size
        par = array("i", [-1]) * self.size if parents else None
        walk, offs = self.walk, self.offsets
        frontier = []
        for s in sources:
            if dist[s] < 0:
                dist[s] = 0
                frontier.append(s)
        remaining = None
        if targets is not None:
            remaining = set(targets) - set(frontier)
            if not remaining:
                return dist, par
        d = 0
        while frontier:
            d += 1
            nxt = []
            for c in frontier:
                for o in offs:
                    n = c + o
                    if walk[n] and dist[n] < 0:
                        dist[n] = d
                        nxt.append(n)
                        if par is not None:
                            par[n] = c
            if remaining is not None:
                remaining.difference_update(nxt)
                if not remaining:
                    break
            frontier = nxt
        return dist, par

    @staticmethod
    def path_from(par, dst):
        out = [dst]
        while par[out[-1]] >= 0:
            out.append(par[out[-1]])
        return out[::-1]

    @property
    def reachable(self):
        if self._reach is None:
            self._reach = self.bfs([self.start])[0]
        return self._reach

    def access_cells(self, pid):
        """Walkable, reachable cells from which product `pid` can be picked."""
        p = self.products[pid]
        i = self.idx(p.x, p.y)
        cells = [i] if self.walk[i] else [i + o for o in self.offsets if self.walk[i + o]]
        cells = [c for c in cells if self.reachable[c] >= 0]
        if not cells:
            raise MapError(f"product {pid} ({p.name}) cannot be reached from the entrance")
        return cells


def load_map(path) -> StoreMap:
    with open(path) as f:
        d = json.load(f)
    prods = [Product(str(p["id"]), p["name"], int(p["x"]), int(p["y"])) for p in d["products"]]
    return StoreMap(d["grid"], prods, d.get("name", "store"), d.get("cell_size_m", 1.0))


_LINE = re.compile(r"^\s*([^:#\s][^:]*?)\s*:\s*(.*?)\s*$")


def parse_shopping_list(text, store):
    """Parse 'id:short name' lines. Returns (product ids in list order, warnings).
    Unknown ids raise MapError; name mismatches and duplicates only warn."""
    ids, warnings, unknown, seen = [], [], [], set()
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = _LINE.match(line)
        if not m:
            raise MapError(f"line {n}: expected 'id:short name', got {line!r}")
        pid, name = m.groups()
        if pid not in store.products:
            unknown.append(pid)
            continue
        if pid in seen:
            warnings.append(f"line {n}: duplicate {pid} ignored")
            continue
        if name and name.lower() != store.products[pid].name.lower():
            warnings.append(f"line {n}: {pid} is '{store.products[pid].name}' in the map, list says '{name}'")
        seen.add(pid)
        ids.append(pid)
    if unknown:
        raise MapError("unknown product ids: " + ", ".join(unknown))
    return ids, warnings
