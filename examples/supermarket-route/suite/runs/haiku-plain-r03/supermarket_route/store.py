"""Store map: a rectangular grid of cells plus localised products.

Grid symbols (one character per cell; row 0 is the top, column 0 the left):
    '#'  blocked: wall, shelving unit, fixture
    '.'  aisle floor (walkable)
    'E'  entrance (walkable; where the picker starts)
    'K'  checkout (walkable; where the basket is ready)

Products are given as {"id", "short_name", "x", "y"}, where (x, y) is the product's
cell (usually a shelf cell). The picker stands on the product's *access cell*: the
product's own cell if it is walkable, otherwise the first walkable 4-neighbour
(up, down, left, right). An explicit "access": [x, y] overrides this.

Nothing assumes a particular shape: L-shapes, islands, dead ends and multi-level
blocks are all just grids.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

WALL, FLOOR, ENTRANCE, CHECKOUT = "#", ".", "E", "K"
WALKABLE = frozenset({FLOOR, ENTRANCE, CHECKOUT})
_SYMBOLS = WALKABLE | {WALL}
_NEIGHBOUR_ORDER = ((0, -1), (0, 1), (-1, 0), (1, 0))


@dataclass(frozen=True)
class Product:
    pid: str
    name: str
    cell: int      # flat index of the product's location
    access: int    # flat index of the walkable cell the picker stands on


@dataclass
class Store:
    name: str
    cell_size_m: float
    width: int
    height: int
    rows: tuple
    walkable: bytearray
    entrances: list
    checkouts: list
    products: dict = field(default_factory=dict)

    @property
    def n_cells(self) -> int:
        return self.width * self.height

    def xy(self, cell: int) -> tuple:
        return cell % self.width, cell // self.width

    def cell_at(self, x: int, y: int) -> int:
        return y * self.width + x

    def default_access(self, cell: int):
        """Walkable cell a picker uses to reach `cell`, or None if there is none."""
        if self.walkable[cell]:
            return cell
        x, y = self.xy(cell)
        for dx, dy in _NEIGHBOUR_ORDER:
            nx, ny = x + dx, y + dy
            if 0 <= nx < self.width and 0 <= ny < self.height:
                idx = self.cell_at(nx, ny)
                if self.walkable[idx]:
                    return idx
        return None

    @classmethod
    def load(cls, path) -> "Store":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    @classmethod
    def from_dict(cls, data: dict) -> "Store":
        rows = data.get("grid")
        if not isinstance(rows, list) or not rows:
            raise ValueError("map needs a non-empty 'grid' list of strings")
        width = len(rows[0])
        if width == 0 or any(len(r) != width for r in rows):
            raise ValueError("all grid rows must be non-empty and have the same length")
        height = len(rows)
        walkable = bytearray(width * height)
        entrances, checkouts = [], []
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                if ch not in _SYMBOLS:
                    raise ValueError(f"invalid grid symbol {ch!r} at x={x}, y={y}")
                idx = y * width + x
                if ch in WALKABLE:
                    walkable[idx] = 1
                if ch == ENTRANCE:
                    entrances.append(idx)
                elif ch == CHECKOUT:
                    checkouts.append(idx)
        if not entrances:
            raise ValueError("map needs at least one entrance 'E'")
        if not checkouts:
            raise ValueError("map needs at least one checkout 'K'")
        cell_size = float(data.get("cell_size_m", 0.5))
        if cell_size <= 0:
            raise ValueError("cell_size_m must be positive")

        store = cls(
            name=str(data.get("name", "store")),
            cell_size_m=cell_size,
            width=width,
            height=height,
            rows=tuple(rows),
            walkable=walkable,
            entrances=entrances,
            checkouts=checkouts,
        )
        for raw in data.get("products", []):
            store._add_product(raw)
        return store

    def _add_product(self, raw: dict) -> None:
        pid = str(raw["id"]).strip()
        if not pid:
            raise ValueError("product with empty id")
        if pid in self.products:
            raise ValueError(f"duplicate product id {pid!r}")
        x, y = int(raw["x"]), int(raw["y"])
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise ValueError(f"product {pid!r} at ({x},{y}) is outside the map")
        cell = self.cell_at(x, y)
        if "access" in raw:
            ax, ay = (int(v) for v in raw["access"])
            if not (0 <= ax < self.width and 0 <= ay < self.height) or not self.walkable[self.cell_at(ax, ay)]:
                raise ValueError(f"explicit access cell for product {pid!r} is not walkable")
            access = self.cell_at(ax, ay)
        else:
            access = self.default_access(cell)
            if access is None:
                raise ValueError(f"product {pid!r} at ({x},{y}) has no walkable cell next to it")
        self.products[pid] = Product(
            pid=pid,
            name=str(raw.get("short_name", raw.get("name", pid))),
            cell=cell,
            access=access,
        )
