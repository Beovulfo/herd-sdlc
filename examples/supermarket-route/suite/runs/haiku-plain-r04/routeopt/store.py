"""Supermarket map model and walking-distance engine (standard library only).

The store is a regular grid. Each cell is either free (walkable) or blocked
(shelf, fixture, wall, pillar). Any layout can be expressed this way, so no
assumption is made about aisles or their orientation.

Products sit on a fixture cell. A picker can grab a product from any walkable
cell touching that fixture (its "access cells"). Movement is 8-connected with
octile costs (1 for straight, sqrt(2) for diagonal) and no corner cutting
through blocked cells.
"""

from __future__ import annotations

import heapq
import json
import math
from dataclasses import dataclass
from pathlib import Path

Cell = tuple[int, int]  # (row, col)

_SQRT2 = math.sqrt(2.0)
_MOVES = (
    (-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
    (-1, -1, _SQRT2), (-1, 1, _SQRT2), (1, -1, _SQRT2), (1, 1, _SQRT2),
)
_ORTHO = ((-1, 0), (1, 0), (0, -1), (0, 1))


def _octile(a: Cell, b: Cell) -> float:
    dr = abs(a[0] - b[0])
    dc = abs(a[1] - b[1])
    return (dr + dc) + (_SQRT2 - 2.0) * min(dr, dc)


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    cell: Cell  # fixture cell that holds the product


class Store:
    """Grid map of a supermarket with localised products."""

    def __init__(
        self,
        name: str,
        layout: list[str],
        cell_size_m: float,
        entrance: Cell,
        products: list[Product],
        checkout: Cell | None = None,
    ) -> None:
        if not layout:
            raise ValueError("layout is empty")
        if cell_size_m <= 0:
            raise ValueError("cell_size_m must be positive")
        self.name = name
        self.cell_size_m = float(cell_size_m)
        self.rows = len(layout)
        self.cols = max(len(r) for r in layout)
        # Flat bytearray: 1 = walkable, 0 = blocked. Short rows are padded as blocked.
        self._free = bytearray(self.rows * self.cols)
        for r, line in enumerate(layout):
            for c, ch in enumerate(line):
                if ch != "#":
                    self._free[r * self.cols + c] = 1

        self.entrance = tuple(entrance)
        if not self.is_free(self.entrance):
            raise ValueError(f"entrance {self.entrance} is not walkable")
        self.checkout = tuple(checkout) if checkout is not None else self.entrance
        if not self.is_free(self.checkout):
            raise ValueError(f"checkout {self.checkout} is not walkable")

        # Walkable cells connected to the entrance. Only these can be visited.
        self._component = self.reachable_from(self.entrance)
        if self.checkout not in self._component:
            raise ValueError(f"checkout {self.checkout} cannot be reached from the entrance")

        self.products: dict[str, Product] = {}
        for p in products:
            if p.id in self.products:
                raise ValueError(f"duplicate product id {p.id!r}")
            self.products[p.id] = p
        self._access: dict[str, tuple[Cell, ...]] = {}
        for p in products:
            acc = self._compute_access(p.cell)
            if not acc:
                raise ValueError(
                    f"product {p.id} at {p.cell} has no walkable access cell reachable from the entrance"
                )
            self._access[p.id] = acc

    # ------------------------------------------------------------------ loading
    @classmethod
    def from_dict(cls, data: dict) -> "Store":
        layout = list(data["layout"])

        def find(ch: str) -> Cell | None:
            for r, line in enumerate(layout):
                c = line.find(ch)
                if c >= 0:
                    return (r, c)
            return None

        entrance = tuple(data["entrance"]) if "entrance" in data else find("S")
        checkout = tuple(data["checkout"]) if "checkout" in data else find("C")
        if entrance is None:
            raise ValueError("no entrance: add 'S' to the layout or an 'entrance' field")
        products = [
            Product(
                id=str(p["id"]),
                name=str(p.get("name", p["id"])),
                cell=(int(p["row"]), int(p["col"])),
            )
            for p in data["products"]
        ]
        return cls(
            name=str(data.get("name", "store")),
            layout=layout,
            cell_size_m=float(data.get("cell_size_m", 0.5)),
            entrance=entrance,
            products=products,
            checkout=checkout,
        )

    @classmethod
    def load(cls, path: str | Path) -> "Store":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    # ------------------------------------------------------------------ grid
    def is_free(self, cell: Cell) -> bool:
        r, c = cell
        return 0 <= r < self.rows and 0 <= c < self.cols and self._free[r * self.cols + c] == 1

    def _compute_access(self, shelf: Cell) -> tuple[Cell, ...]:
        r, c = shelf
        cells = [(r + dr, c + dc) for dr, dc in _ORTHO if self.is_free((r + dr, c + dc))]
        if self.is_free(shelf):  # product standing on walkable floor
            cells.append(shelf)
        return tuple(sorted(c for c in set(cells) if c in self._component))

    def access_cells(self, product_id: str) -> tuple[Cell, ...]:
        return self._access[product_id]

    def _neighbours(self, cell: Cell):
        r, c = cell
        for dr, dc, cost in _MOVES:
            nxt = (r + dr, c + dc)
            if not self.is_free(nxt):
                continue
            # No corner cutting: a diagonal step needs both orthogonal cells free.
            if dr and dc and not (self.is_free((r + dr, c)) and self.is_free((r, c + dc))):
                continue
            yield nxt, cost

    def path_length_m(self, path: list[Cell]) -> float:
        total = 0.0
        for a, b in zip(path, path[1:]):
            total += (_SQRT2 if (a[0] != b[0] and a[1] != b[1]) else 1.0)
        return total * self.cell_size_m

    def shortest_path(self, src: Cell, dst: Cell) -> tuple[float, list[Cell]]:
        """A* search. Returns (distance_m, cell path); (inf, []) if unreachable."""
        if src == dst:
            return 0.0, [src]
        g = {src: 0.0}
        parent: dict[Cell, Cell | None] = {src: None}
        closed: set[Cell] = set()
        heap = [(_octile(src, dst), 0.0, src)]
        found = False
        while heap:
            _, gc, cur = heapq.heappop(heap)
            if cur in closed:
                continue
            if cur == dst:
                found = True
                break
            closed.add(cur)
            for nxt, cost in self._neighbours(cur):
                ng = gc + cost
                if ng < g.get(nxt, math.inf):
                    g[nxt] = ng
                    parent[nxt] = cur
                    heapq.heappush(heap, (ng + _octile(nxt, dst), ng, nxt))
        if not found:
            return math.inf, []
        path = [dst]
        while parent[path[-1]] is not None:
            path.append(parent[path[-1]])
        path.reverse()
        return self.path_length_m(path), path

    def distances_from(self, src: Cell, targets: set[Cell]) -> dict[Cell, float]:
        """Dijkstra from src, stopping once every target is settled. Metres."""
        remaining = set(targets)
        dist = {src: 0.0}
        settled: dict[Cell, float] = {}
        heap = [(0.0, src)]
        while heap and remaining:
            d, cur = heapq.heappop(heap)
            if cur in settled:
                continue
            settled[cur] = d
            remaining.discard(cur)
            for nxt, cost in self._neighbours(cur):
                nd = d + cost
                if nd < dist.get(nxt, math.inf):
                    dist[nxt] = nd
                    heapq.heappush(heap, (nd, nxt))
        return {t: settled[t] * self.cell_size_m for t in targets if t in settled}

    def reachable_from(self, src: Cell) -> set[Cell]:
        seen = {src}
        stack = [src]
        while stack:
            cur = stack.pop()
            for nxt, _ in self._neighbours(cur):
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return seen


def parse_shopping_list(text: str, store: Store) -> list[Product]:
    """Parse lines of the form 'id:short name' (the short name is informational).

    Blank lines and lines starting with '#' are ignored. Every id must exist on
    the store map; unknown ids raise ValueError listing all of them.
    """
    picks: list[Product] = []
    unknown: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        pid = line.split(":", 1)[0].strip()
        if pid in store.products:
            picks.append(store.products[pid])
        else:
            unknown.append(pid)
    if unknown:
        raise ValueError(f"product ids not found on the store map: {', '.join(unknown)}")
    if not picks:
        raise ValueError("shopping list is empty")
    return picks
