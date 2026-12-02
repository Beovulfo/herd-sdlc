"""Store map model: a grid of cells + products located on it.

JSON format (see README):
  {"name": str, "cell_m": 0.5,
   "grid": ["#####", "#S.E#", ...],        # '#' blocked (shelf/wall), '.' floor,
                                            # 'S' start/entrance, 'E' end/checkout
   "products": [{"id": "P00001", "name": "milk-1l", "x": 3, "y": 0}, ...]}
A product sits on a cell (usually a shelf cell). The picker can pick it from
any walkable cell 4-adjacent to it (or from the cell itself if it is walkable).
"""
from __future__ import annotations
import json
from dataclasses import dataclass


class StoreError(ValueError):
    pass


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    x: int
    y: int
    pick_s: float | None = None  # optional per-product pick time override


class Store:
    def __init__(self, name, grid, products, cell_m=0.5):
        rows = [str(r) for r in grid]
        if not rows or not rows[0]:
            raise StoreError("empty grid")
        if any(len(r) != len(rows[0]) for r in rows):
            raise StoreError("grid rows must all have the same length")
        bad = set("".join(rows)) - set("#.SE")
        if bad:
            raise StoreError(f"unknown grid characters: {sorted(bad)}")
        if cell_m <= 0:
            raise StoreError("cell_m must be > 0")
        self.name, self.rows, self.cell_m = name, rows, float(cell_m)
        self.h, self.w = len(rows), len(rows[0])
        starts = [(x, y) for y, r in enumerate(rows) for x, c in enumerate(r) if c == "S"]
        ends = [(x, y) for y, r in enumerate(rows) for x, c in enumerate(r) if c == "E"]
        if len(starts) != 1:
            raise StoreError("grid needs exactly one 'S' (entrance/start) cell")
        if len(ends) > 1:
            raise StoreError("grid has more than one 'E' (checkout/end) cell")
        self.start = starts[0]
        self.end = ends[0] if ends else self.start
        self.products: dict[str, Product] = {}
        for p in products:
            if p.id in self.products:
                raise StoreError(f"duplicate product id {p.id}")
            if not (0 <= p.x < self.w and 0 <= p.y < self.h):
                raise StoreError(f"product {p.id} is outside the map")
            self.products[p.id] = p

    def is_free(self, x, y):
        return 0 <= x < self.w and 0 <= y < self.h and self.rows[y][x] != "#"

    def access_cells(self, p: Product):
        if self.is_free(p.x, p.y):
            return [(p.x, p.y)]
        cells = [(p.x + dx, p.y + dy) for dx, dy in ((0, 1), (1, 0), (0, -1), (-1, 0))
                 if self.is_free(p.x + dx, p.y + dy)]
        if not cells:
            raise StoreError(f"product {p.id} ({p.name}) has no walkable cell next to it")
        return cells

    # ---- (de)serialisation
    def to_dict(self):
        prods = []
        for p in self.products.values():
            d = {"id": p.id, "name": p.name, "x": p.x, "y": p.y}
            if p.pick_s is not None:
                d["pick_s"] = p.pick_s
            prods.append(d)
        return {"name": self.name, "cell_m": self.cell_m, "grid": self.rows, "products": prods}

    @classmethod
    def from_dict(cls, d):
        try:
            prods = [Product(str(p["id"]), str(p.get("name", p["id"])), int(p["x"]), int(p["y"]),
                             p.get("pick_s")) for p in d["products"]]
            return cls(d.get("name", "store"), d["grid"], prods, d.get("cell_m", 0.5))
        except KeyError as e:
            raise StoreError(f"missing field in store JSON: {e}") from None

    @classmethod
    def load(cls, path):
        with open(path) as f:
            return cls.from_dict(json.load(f))

    def save(self, path):
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, separators=(",", ":"))


def parse_shopping_list(text, store):
    """Parse lines 'id:short name' (or just 'id'). Returns (products, warnings).
    The id is authoritative; blank lines and '#' comments are ignored; repeated
    ids collapse into a single stop."""
    out, warns, seen, unknown = [], [], set(), []
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        pid, _, name = (s.strip() for s in line.partition(":"))
        p = store.products.get(pid)
        if p is None:
            unknown.append(f"line {n}: {pid}")
            continue
        if name and name != p.name:
            warns.append(f"line {n}: name '{name}' differs from store name '{p.name}' for {pid}")
        if pid in seen:
            warns.append(f"line {n}: duplicate {pid} ignored")
            continue
        seen.add(pid)
        out.append(p)
    if unknown:
        raise StoreError("products not in this store: " + "; ".join(unknown))
    return out, warns
