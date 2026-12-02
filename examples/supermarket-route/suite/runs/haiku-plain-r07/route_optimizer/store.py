"""Supermarket map and product localisation.

Map format (JSON)::

    {
      "name": "My store",
      "cell_size_m": 0.5,                 # physical size of one grid cell
      "grid": [                           # one string per row, top to bottom
        "##########",
        "#........#",
        "#.S..P...#",
        "##########"
      ],
      "products": [                       # every product localised on the map
        {"id": "SKU-1", "short_name": "MILK 1L", "x": 3, "y": 0}
      ],
      "entrance": [2, 2],                 # optional if the grid contains an 'S'
      "packing_point": [5, 2]             # optional if the grid contains a 'P'
    }

Grid characters: ``#`` is a wall / fixture (never walkable). Every other
character is walkable floor. ``S`` and ``P`` are walkable markers for the
entrance (route start) and the packing point (basket hand-over, route end).

A product occupies one cell on its shelf (``x``, ``y``). That cell is treated
as blocked; the product is picked from a walkable cell next to it. Products
can sit on any shelf, in any orientation, so the layout is not constrained.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

Cell = tuple[int, int]  # (x, y) = (column, row)

WALL = "#"
ENTRANCE_MARK = "S"
PACKING_MARK = "P"


@dataclass(frozen=True)
class Product:
    id: str
    short_name: str
    shelf_cell: Cell


class StoreMap:
    """Walkable grid + product localisation for one supermarket."""

    def __init__(
        self,
        name: str,
        cell_size_m: float,
        rows: list[str],
        products: list[Product],
        entrance: Cell,
        packing_point: Cell,
    ) -> None:
        if cell_size_m <= 0:
            raise ValueError("cell_size_m must be positive")
        if not rows:
            raise ValueError("the map grid is empty")
        width = len(rows[0])
        if width == 0 or any(len(r) != width for r in rows):
            raise ValueError("all grid rows must be non-empty and have the same length")

        self.name = name
        self.cell_size_m = float(cell_size_m)
        self.rows = list(rows)
        self.width = width
        self.height = len(rows)
        self._walkable = [[ch != WALL for ch in row] for row in rows]
        self.neighbour_cache: dict = {}  # filled lazily by routing

        self.products: dict[str, Product] = {}
        for p in products:
            if p.id in self.products:
                raise ValueError(f"duplicate product id {p.id!r}")
            if not self.in_bounds(p.shelf_cell):
                raise ValueError(f"product {p.id!r} is outside the map at {p.shelf_cell}")
            self.products[p.id] = p
            x, y = p.shelf_cell
            self._walkable[y][x] = False  # shelves block walking

        for label, cell in (("entrance", entrance), ("packing point", packing_point)):
            if not self.is_walkable(cell):
                raise ValueError(f"{label} {cell} is not a walkable cell")
        self.entrance = entrance
        self.packing_point = packing_point

        # Product -> the walkable cell the delivery guy stands on to pick it.
        # Deterministic and route-independent: the walkable side nearest the
        # entrance. Baseline and optimized routes use the same pick cells, so
        # the comparison stays fair.
        self._access: dict[str, Cell] = {
            p.id: self._choose_access_cell(p) for p in self.products.values()
        }

    # ------------------------------------------------------------------ grid
    def in_bounds(self, cell: Cell) -> bool:
        x, y = cell
        return 0 <= x < self.width and 0 <= y < self.height

    def is_walkable(self, cell: Cell) -> bool:
        x, y = cell
        return 0 <= x < self.width and 0 <= y < self.height and self._walkable[y][x]

    def xy_m(self, cell: Cell) -> tuple[float, float]:
        """Physical centre of a cell, in metres from the top-left corner."""
        return ((cell[0] + 0.5) * self.cell_size_m, (cell[1] + 0.5) * self.cell_size_m)

    # -------------------------------------------------------------- products
    def pick_cell(self, product_id: str) -> Cell:
        try:
            return self._access[product_id]
        except KeyError:
            raise KeyError(f"product {product_id!r} is not localised on this map") from None

    def _choose_access_cell(self, product: Product) -> Cell:
        x, y = product.shelf_cell
        candidates = [
            (x + dx, y + dy)
            for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0))
            if self.is_walkable((x + dx, y + dy))
        ]
        if not candidates:
            raise ValueError(f"product {product.id!r} has no walkable cell next to its shelf")
        ex, ey = self.entrance
        return min(candidates, key=lambda c: (c[0] - ex) ** 2 + (c[1] - ey) ** 2)


# ---------------------------------------------------------------- loading
def _find_marker(rows: list[str], mark: str, label: str) -> Cell:
    hits = [(x, y) for y, row in enumerate(rows) for x, ch in enumerate(row) if ch == mark]
    if len(hits) != 1:
        raise ValueError(
            f"{label}: expected exactly one '{mark}' in the grid or an explicit position, "
            f"found {len(hits)}"
        )
    return hits[0]


def store_from_dict(data: dict) -> StoreMap:
    rows = list(data["grid"])
    entrance = tuple(data["entrance"]) if "entrance" in data else _find_marker(rows, ENTRANCE_MARK, "entrance")
    packing = (
        tuple(data["packing_point"])
        if "packing_point" in data
        else _find_marker(rows, PACKING_MARK, "packing point")
    )
    products = [
        Product(
            id=str(p["id"]),
            short_name=str(p.get("short_name", p["id"])),
            shelf_cell=(int(p["x"]), int(p["y"])),
        )
        for p in data.get("products", [])
    ]
    return StoreMap(
        name=str(data.get("name", "store")),
        cell_size_m=float(data.get("cell_size_m", 0.5)),
        rows=rows,
        products=products,
        entrance=(int(entrance[0]), int(entrance[1])),
        packing_point=(int(packing[0]), int(packing[1])),
    )


def load_store(path: str | Path) -> StoreMap:
    return store_from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def store_to_dict(store: StoreMap) -> dict:
    return {
        "name": store.name,
        "cell_size_m": store.cell_size_m,
        "grid": store.rows,
        "products": [
            {"id": p.id, "short_name": p.short_name, "x": p.shelf_cell[0], "y": p.shelf_cell[1]}
            for p in store.products.values()
        ],
        "entrance": list(store.entrance),
        "packing_point": list(store.packing_point),
    }


# ------------------------------------------------------------ shopping list
def parse_shopping_list(text: str) -> list[tuple[str, str | None]]:
    """Parse ``id:short name`` entries separated by newlines or commas.

    The short name is optional. Blank lines and ``#`` comments are ignored.
    Duplicate ids are kept only once (first occurrence wins).
    """
    items: list[tuple[str, str | None]] = []
    seen: set[str] = set()
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        for token in line.split(","):
            token = token.strip()
            if not token:
                continue
            pid, _, name = token.partition(":")
            pid = pid.strip()
            if not pid or pid in seen:
                continue
            seen.add(pid)
            items.append((pid, name.strip() or None))
    return items


def octile_m(a: Cell, b: Cell, cell_size_m: float) -> float:
    """Admissible grid heuristic in metres for 8-connected movement."""
    dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
    return cell_size_m * (max(dx, dy) + (math.sqrt(2.0) - 1.0) * min(dx, dy))
