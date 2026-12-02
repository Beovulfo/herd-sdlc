"""Supermarket map model: a walkable grid plus products localised on it.

Map format (JSON)::

    {
      "name": "demo",
      "cell_size_m": 1.0,
      "layout": [
        "E.........C",     # '.' aisle, 'E' entrance, 'C' checkout (walkable)
        ".###..####.",     # '#' shelf / wall / fixture (blocked)
        "..........."
      ],
      "products": [
        {"id": "P001", "name": "Milk 1L", "x": 1, "y": 1}
      ]
    }

Product (x, y) is the cell where the product sits. If that cell is blocked
(a shelf), the pick point is the first walkable orthogonal neighbour
(N, E, S, W order). Any layout works: the grid only needs one entrance and
one checkout.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

BLOCKED = "#"
WALKABLE_CHARS = frozenset(".EC")
ORTHO = ((0, -1), (1, 0), (0, 1), (-1, 0))  # N, E, S, W


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    x: int  # column of the product location (cell units)
    y: int  # row of the product location (cell units)


class Store:
    def __init__(
        self,
        name: str,
        cell_size_m: float,
        layout: Sequence[str],
        products: Iterable[Product] = (),
    ) -> None:
        if cell_size_m <= 0:
            raise ValueError("cell_size_m must be positive")
        if not layout:
            raise ValueError("layout is empty")
        width = len(layout[0])
        if any(len(row) != width for row in layout):
            raise ValueError("all layout rows must have the same length")
        unknown = {c for row in layout for c in row} - WALKABLE_CHARS - {BLOCKED}
        if unknown:
            raise ValueError(f"unknown map characters: {sorted(unknown)}")

        self.name = name
        self.cell_size_m = float(cell_size_m)
        self.layout = list(layout)
        self.width = width
        self.height = len(layout)

        entrances = self._find("E")
        checkouts = self._find("C")
        if not entrances:
            raise ValueError("map needs an entrance 'E'")
        if not checkouts:
            raise ValueError("map needs a checkout 'C'")
        self.entrance = entrances[0]
        self.checkout = checkouts[0]

        self.products: dict[str, Product] = {}
        for p in products:
            if p.id in self.products:
                raise ValueError(f"duplicate product id {p.id!r}")
            if not self.in_bounds(p.x, p.y):
                raise ValueError(f"product {p.id!r} lies outside the map")
            self.products[p.id] = p

    # ----- grid helpers -------------------------------------------------
    def _find(self, char: str) -> list[tuple[int, int]]:
        return [
            (x, y)
            for y, row in enumerate(self.layout)
            for x, c in enumerate(row)
            if c == char
        ]

    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def is_walkable(self, x: int, y: int) -> bool:
        return self.in_bounds(x, y) and self.layout[y][x] in WALKABLE_CHARS

    def pick_point(self, product: Product) -> tuple[int, int]:
        """Walkable cell from which the product can be picked."""
        if self.is_walkable(product.x, product.y):
            return (product.x, product.y)
        for dx, dy in ORTHO:
            x, y = product.x + dx, product.y + dy
            if self.is_walkable(x, y):
                return (x, y)
        raise ValueError(
            f"product {product.id!r} ({product.name}) has no walkable aisle next to it"
        )

    # ----- serialisation ------------------------------------------------
    @classmethod
    def from_dict(cls, data: dict) -> "Store":
        products = [
            Product(
                id=str(p["id"]).strip(),
                name=str(p.get("name", p["id"])).strip(),
                x=int(p["x"]),
                y=int(p["y"]),
            )
            for p in data.get("products", [])
        ]
        return cls(
            name=data.get("name", "store"),
            cell_size_m=data["cell_size_m"],
            layout=data["layout"],
            products=products,
        )

    @classmethod
    def load(cls, path: str | Path) -> "Store":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "cell_size_m": self.cell_size_m,
            "layout": self.layout,
            "products": [
                {"id": p.id, "name": p.name, "x": p.x, "y": p.y}
                for p in self.products.values()
            ],
        }


def parse_order(store: Store, entries: Iterable[object]) -> list[Product]:
    """Resolve a customer's list. Entries are 'id:short name' strings or
    {"id": ..., "name": ...} objects. Names are taken from the map; only the
    id is used for lookup."""
    result: list[Product] = []
    seen: set[str] = set()
    for entry in entries:
        if isinstance(entry, str):
            pid = entry.partition(":")[0].strip()
        elif isinstance(entry, dict):
            pid = str(entry["id"]).strip()
        else:
            raise ValueError(f"unsupported order entry: {entry!r}")
        if pid not in store.products:
            raise KeyError(f"product {pid!r} is not localised on the map")
        if pid in seen:
            raise ValueError(f"product {pid!r} requested more than once")
        seen.add(pid)
        result.append(store.products[pid])
    return result
