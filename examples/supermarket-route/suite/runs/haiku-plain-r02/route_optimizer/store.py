"""Supermarket map model: grid layout, product locations and basket parsing.

Map format (JSON)::

    {
      "name": "Demo",
      "cell_size_m": 0.5,
      "grid": ["##########", "E........X", "##########"],
      "products": [{"id": "P00001", "short_name": "Milk 1L", "x": 3, "y": 0}]
    }

* ``#`` is an obstacle (shelf, wall, pillar). Every other character is walkable.
* ``E`` marks the entrance (where the delivery guy starts), ``X`` the checkout
  (where the basket is delivered).
* A product sits on a cell (``x`` = column, ``y`` = row), normally a shelf cell.
  The shopper can pick it from any walkable 4-neighbour of that cell.

Cells are addressed by a flat index ``y * width + x`` for speed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

OBSTACLE = "#"
ENTRANCE = "E"
CHECKOUT = "X"
NEIGHBOUR_OFFSETS = ((1, 0), (-1, 0), (0, 1), (0, -1))


@dataclass(frozen=True)
class Product:
    id: str
    short_name: str
    x: int
    y: int


class Store:
    def __init__(self, name: str, cell_size_m: float, grid: list[str], products: list[Product]):
        if not grid or not grid[0]:
            raise ValueError("map grid is empty")
        width = len(grid[0])
        if any(len(row) != width for row in grid):
            raise ValueError("all map rows must have the same length")
        if cell_size_m <= 0:
            raise ValueError("cell_size_m must be positive")

        self.name = name
        self.cell_size_m = float(cell_size_m)
        self.width = width
        self.height = len(grid)
        self.size = width * self.height
        self.walkable = [ch != OBSTACLE for row in grid for ch in row]

        entrances = self._cells_with(ENTRANCE, grid)
        checkouts = self._cells_with(CHECKOUT, grid)
        if not entrances or not checkouts:
            raise ValueError("map needs at least one 'E' (entrance) and one 'X' (checkout) cell")
        self.entrance = entrances[0]
        self.checkout = checkouts[0]

        self.products: dict[str, Product] = {}
        for p in products:
            if p.id in self.products:
                raise ValueError(f"duplicate product id {p.id!r}")
            if not (0 <= p.x < width and 0 <= p.y < self.height):
                raise ValueError(f"product {p.id} is outside the map")
            self.products[p.id] = p
        self._access_cache: dict[str, list[int]] = {}

    @staticmethod
    def _cells_with(ch: str, grid: list[str]) -> list[int]:
        width = len(grid[0])
        return [y * width + x for y, row in enumerate(grid) for x, c in enumerate(row) if c == ch]

    def index(self, x: int, y: int) -> int:
        return y * self.width + x

    def xy(self, i: int) -> tuple[int, int]:
        return i % self.width, i // self.width

    def neighbours(self, i: int):
        """Walkable 4-neighbours of flat cell ``i``."""
        w = self.width
        x = i % w
        if x > 0 and self.walkable[i - 1]:
            yield i - 1
        if x < w - 1 and self.walkable[i + 1]:
            yield i + 1
        if i >= w and self.walkable[i - w]:
            yield i - w
        if i + w < self.size and self.walkable[i + w]:
            yield i + w

    def access_cells(self, product_id: str) -> list[int]:
        """Walkable cells from which a shopper can pick the product."""
        if product_id not in self._access_cache:
            p = self.products[product_id]
            cells = []
            if self.walkable[self.index(p.x, p.y)]:
                cells.append(self.index(p.x, p.y))
            for dx, dy in NEIGHBOUR_OFFSETS:
                nx, ny = p.x + dx, p.y + dy
                if 0 <= nx < self.width and 0 <= ny < self.height and self.walkable[self.index(nx, ny)]:
                    cells.append(self.index(nx, ny))
            if not cells:
                raise ValueError(f"product {product_id} has no walkable access cell")
            self._access_cache[product_id] = cells
        return self._access_cache[product_id]

    @classmethod
    def from_dict(cls, data: dict) -> "Store":
        products = [
            Product(
                id=str(p["id"]),
                short_name=str(p.get("short_name", p["id"])),
                x=int(p["x"]),
                y=int(p["y"]),
            )
            for p in data.get("products", [])
        ]
        return cls(
            name=str(data.get("name", "store")),
            cell_size_m=float(data.get("cell_size_m", 0.5)),
            grid=list(data["grid"]),
            products=products,
        )

    @classmethod
    def load(cls, path: str | Path) -> "Store":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def parse_basket(store: Store, lines) -> list[Product]:
    """Parse ``id:short name`` lines (the short name is informational only).

    Lines may also be a bare ``id``. Blank lines and ``#`` comments are ignored.
    The order of the lines is the customer's list order (the baseline route).
    """
    items: list[Product] = []
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        product_id = line.split(":", 1)[0].strip()
        if product_id not in store.products:
            raise ValueError(f"product {product_id!r} is not located on the store map")
        items.append(store.products[product_id])
    return items


def load_basket(store: Store, path: str | Path) -> list[Product]:
    return parse_basket(store, Path(path).read_text(encoding="utf-8").splitlines())
