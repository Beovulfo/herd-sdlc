"""Store model: a walkable grid, product locations and shortest walking paths.

Map layout: a list of equal-length text rows (top to bottom), one character per
grid cell of ``cell_size_m`` metres:

    '#'  blocked: walls, shelving units, fixtures, pillars
    'E'  entrance: where the delivery guy starts (optional, else first 'E' found)
    'K'  checkout / packing point: where the basket is ready (optional, else first 'K')
    any other character is a walkable aisle cell

Products are placed by cell coordinates ``(x, y)`` (x = column, y = row). A product
normally sits on a blocked shelf cell; the picker stands on a walkable 4-neighbour
of it (the first one found in N, E, S, W order). A product on a walkable cell is
picked from that cell.
"""

from __future__ import annotations

import heapq
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

BLOCKED = "#"
ENTRANCE_MARK = "E"
CHECKOUT_MARK = "K"
SQRT2 = math.sqrt(2.0)

Cell = tuple[int, int]

# 8-connected moves with their cost in cells. Diagonals are only allowed when both
# orthogonal neighbours are walkable, so the walker cannot cut through shelf corners.
_NEIGHBOURS = (
    (1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
    (1, 1, SQRT2), (1, -1, SQRT2), (-1, 1, SQRT2), (-1, -1, SQRT2),
)
_ACCESS_SIDES = ((0, -1), (1, 0), (0, 1), (-1, 0))


class MapError(ValueError):
    """Malformed map, unknown product, or an item that cannot be reached."""


@dataclass(frozen=True)
class Product:
    id: str
    short_name: str
    x: int
    y: int

    @property
    def location(self) -> Cell:
        return (self.x, self.y)


@dataclass(frozen=True)
class ShoppingItem:
    """One line of a customer's shopping list (as written by the customer)."""

    id: str
    short_name: str = ""


def _octile(a: Cell, b: Cell) -> float:
    """Admissible and consistent A* heuristic for 8-connected grids."""
    dx = abs(a[0] - b[0])
    dy = abs(a[1] - b[1])
    return (dx + dy) + (SQRT2 - 2.0) * min(dx, dy)


class StoreMap:
    def __init__(
        self,
        name: str,
        layout: Iterable[str],
        products: Iterable[Product],
        cell_size_m: float = 1.0,
        entrance: Optional[Iterable[int]] = None,
        checkout: Optional[Iterable[int]] = None,
    ) -> None:
        rows = [str(r) for r in layout]
        if not rows:
            raise MapError("layout has no rows")
        width = len(rows[0])
        if width == 0 or any(len(r) != width for r in rows):
            raise MapError("all layout rows must have the same, non-zero length")
        if cell_size_m <= 0:
            raise MapError("cell_size_m must be positive")

        self.name = name
        self.rows = rows
        self.width = width
        self.height = len(rows)
        self.cell_size_m = float(cell_size_m)
        self.entrance = self._resolve_point(entrance, ENTRANCE_MARK, "entrance")
        self.checkout = self._resolve_point(checkout, CHECKOUT_MARK, "checkout")

        self.products: dict[str, Product] = {}
        for p in products:
            if p.id in self.products:
                raise MapError(f"duplicate product id {p.id!r}")
            if not self.inside(p.location):
                raise MapError(f"product {p.id} at {p.location} is outside the map")
            self.products[p.id] = p

        self._access_cache: dict[str, Optional[Cell]] = {}
        self._dist_cache: dict[tuple[Cell, Cell], float] = {}

    # ------------------------------------------------------------------ geometry
    def inside(self, cell: Cell) -> bool:
        return 0 <= cell[0] < self.width and 0 <= cell[1] < self.height

    def walkable(self, cell: Cell) -> bool:
        return self.inside(cell) and self.rows[cell[1]][cell[0]] != BLOCKED

    def access_cell(self, product: Product) -> Optional[Cell]:
        """Walkable cell the picker stands on to take ``product`` (None if unreachable)."""
        if product.id not in self._access_cache:
            x, y = product.location
            if self.walkable((x, y)):
                cell: Optional[Cell] = (x, y)
            else:
                cell = next(
                    ((x + dx, y + dy) for dx, dy in _ACCESS_SIDES if self.walkable((x + dx, y + dy))),
                    None,
                )
            self._access_cache[product.id] = cell
        return self._access_cache[product.id]

    # ---------------------------------------------------------------- pathfinding
    def shortest_path(self, start: Cell, goal: Cell) -> Optional[tuple[float, list[Cell]]]:
        """A* over the grid. Returns (cost in cells, cell path) or None if unreachable."""
        if not self.walkable(start) or not self.walkable(goal):
            return None
        if start == goal:
            return 0.0, [start]

        g_score: dict[Cell, float] = {start: 0.0}
        parent: dict[Cell, Optional[Cell]] = {start: None}
        closed: set[Cell] = set()
        heap: list[tuple[float, float, Cell]] = [(_octile(start, goal), 0.0, start)]

        while heap:
            _, g, cur = heapq.heappop(heap)
            if cur in closed:
                continue
            if cur == goal:
                path = []
                node: Optional[Cell] = cur
                while node is not None:
                    path.append(node)
                    node = parent[node]
                path.reverse()
                return g, path
            closed.add(cur)
            cx, cy = cur
            for dx, dy, step in _NEIGHBOURS:
                nxt = (cx + dx, cy + dy)
                if nxt in closed or not self.walkable(nxt):
                    continue
                if dx and dy and not (self.walkable((cx + dx, cy)) and self.walkable((cx, cy + dy))):
                    continue
                ng = g + step
                if ng < g_score.get(nxt, math.inf):
                    g_score[nxt] = ng
                    parent[nxt] = cur
                    heapq.heappush(heap, (ng + _octile(nxt, goal), ng, nxt))
        return None

    def distance_m(self, a: Cell, b: Cell) -> float:
        """Walking distance in metres between two walkable cells (inf if unreachable)."""
        if a == b:
            return 0.0
        key = (a, b) if a < b else (b, a)
        if key not in self._dist_cache:
            found = self.shortest_path(a, b)
            self._dist_cache[key] = found[0] * self.cell_size_m if found else math.inf
        return self._dist_cache[key]

    def step_length_m(self, a: Cell, b: Cell) -> float:
        diagonal = a[0] != b[0] and a[1] != b[1]
        return self.cell_size_m * (SQRT2 if diagonal else 1.0)

    # ------------------------------------------------------------------- loading
    def _resolve_point(self, given: Optional[Iterable[int]], mark: str, label: str) -> Cell:
        if given is not None:
            x, y = given
            cell: Optional[Cell] = (int(x), int(y))
        else:
            cell = None
            for y, row in enumerate(self.rows):
                x = row.find(mark)
                if x != -1:
                    cell = (x, y)
                    break
            if cell is None:
                raise MapError(f"no '{mark}' ({label}) cell in layout and no {label} given")
        if not self.walkable(cell):
            raise MapError(f"{label} {cell} is not a walkable cell")
        return cell

    @classmethod
    def from_dict(cls, data: dict) -> "StoreMap":
        try:
            products = [
                Product(
                    id=str(p["id"]),
                    short_name=str(p.get("short_name", p["id"])),
                    x=int(p["x"]),
                    y=int(p["y"]),
                )
                for p in data["products"]
            ]
            return cls(
                name=str(data.get("name", "store")),
                layout=list(data["layout"]),
                products=products,
                cell_size_m=float(data.get("cell_size_m", 1.0)),
                entrance=data.get("entrance"),
                checkout=data.get("checkout"),
            )
        except (KeyError, TypeError) as exc:
            raise MapError(f"malformed map file: {exc}") from exc

    @classmethod
    def from_json(cls, path: str | Path) -> "StoreMap":
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise MapError(f"{path}: invalid JSON: {exc}") from exc
        return cls.from_dict(data)


def parse_shopping_line(line: str, lineno: int = 0) -> ShoppingItem:
    product_id, _, name = line.partition(":")
    product_id = product_id.strip()
    if not product_id:
        where = f"line {lineno}: " if lineno else ""
        raise MapError(f"{where}expected 'id:short name', got {line!r}")
    return ShoppingItem(product_id, name.strip())


def load_shopping_list(path: str | Path) -> list[ShoppingItem]:
    """Read a shopping list: text lines 'id:short name' (or JSON list of strings/objects)."""
    text = Path(path).read_text(encoding="utf-8")
    if str(path).lower().endswith(".json"):
        try:
            entries = json.loads(text)
        except json.JSONDecodeError as exc:
            raise MapError(f"{path}: invalid JSON: {exc}") from exc
        items = []
        for entry in entries:
            if isinstance(entry, str):
                items.append(parse_shopping_line(entry))
            else:
                items.append(ShoppingItem(str(entry["id"]), str(entry.get("short_name", ""))))
        return items

    items = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if line and not line.startswith("#"):
            items.append(parse_shopping_line(line, lineno))
    return items


def resolve_items(store: StoreMap, items: Iterable[ShoppingItem]) -> tuple[list[Product], list[str]]:
    """Map shopping-list entries to products. Returns (products, warnings).

    Unknown product ids and unreachable products are errors; duplicates are dropped
    with a warning.
    """
    products: list[Product] = []
    warnings: list[str] = []
    unknown: list[str] = []
    seen: set[str] = set()
    for item in items:
        product = store.products.get(item.id)
        if product is None:
            unknown.append(item.id)
            continue
        if product.id in seen:
            warnings.append(f"{product.id} listed twice; duplicate ignored")
            continue
        seen.add(product.id)
        if item.short_name and item.short_name != product.short_name:
            warnings.append(
                f"{product.id}: list name {item.short_name!r} differs from map name {product.short_name!r}"
            )
        if store.access_cell(product) is None:
            raise MapError(f"product {product.id} ({product.short_name}) has no walkable access cell")
        products.append(product)
    if unknown:
        raise MapError("products not found in map: " + ", ".join(unknown))
    return products, warnings
