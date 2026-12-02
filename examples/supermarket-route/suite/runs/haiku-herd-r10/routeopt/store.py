"""Map and list loading with strict validation. Every refusal is an InputError."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from .grid import Grid


class InputError(Exception):
    """A refused input. Its text is the one line shown to the user."""


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    x: int
    y: int


@dataclass
class Store:
    grid: Grid
    start: int                 # cell index of the start
    end: int | None            # cell index of the checkout, or None
    products: dict             # id -> Product (every valid product in the map)
    pick: dict                 # id -> cell index the picker stands on to take it
    warnings: list = field(default_factory=list)


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _cell(value, label, grid):
    if not isinstance(value, list) or len(value) != 2 or not all(_is_int(v) for v in value):
        raise InputError(f"map: {label} must be [x, y] with whole numbers")
    x, y = value
    if not grid.in_bounds(x, y):
        raise InputError(f"map: {label} [{x}, {y}] is outside the grid")
    cell = grid.index(x, y)
    if not grid.is_open(cell):
        raise InputError(f"map: {label} [{x}, {y}] is blocked")
    return cell


def _product(raw, position, grid):
    if not isinstance(raw, dict):
        raise InputError(f"map: product {position} must be a JSON object")
    for key in ("id", "name", "x", "y"):
        if key not in raw:
            raise InputError(f"map: product {position} has no '{key}'")
    pid = raw["id"]
    if isinstance(pid, bool) or not isinstance(pid, (str, int)) or not str(pid).strip():
        raise InputError(f"map: product {position} has an invalid id")
    pid = str(pid).strip()
    name = raw["name"]
    if not isinstance(name, str) or not name.strip():
        raise InputError(f"map: product {pid} has no name")
    x, y = raw["x"], raw["y"]
    if not (_is_int(x) and _is_int(y)):
        raise InputError(f"map: product {pid} position must be whole numbers")
    if not grid.in_bounds(x, y):
        raise InputError(f"map: product {pid} at [{x}, {y}] is outside the grid")
    return Product(pid, name.strip(), x, y)


def parse_map(data):
    """Validate a decoded map (dict) and build a Store."""
    if not isinstance(data, dict):
        raise InputError("map: the top level must be a JSON object")
    rows = data.get("grid")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, str) for r in rows):
        raise InputError("map: 'grid' must be a non-empty list of strings")
    if len(rows[0]) == 0 or any(len(r) != len(rows[0]) for r in rows):
        raise InputError("map: all grid rows must have the same non-zero length")
    bad = sorted({c for r in rows for c in r if c not in ".#"})
    if bad:
        raise InputError(f"map: unknown grid character {bad[0]!r}; use '.' for walkable, '#' for blocked")
    grid = Grid(rows)
    if "start" not in data:
        raise InputError("map: 'start' is missing")
    start = _cell(data["start"], "start", grid)
    dist, _ = grid.search(start)
    end = None
    if data.get("end") is not None:
        end = _cell(data["end"], "end", grid)
        if dist[end] < 0:
            raise InputError("map: end cell cannot be reached from start")
    raw_products = data.get("products", [])
    if not isinstance(raw_products, list):
        raise InputError("map: 'products' must be a list")
    products = {}
    for position, raw in enumerate(raw_products, start=1):
        product = _product(raw, position, grid)
        previous = products.get(product.id)
        if previous is None:
            products[product.id] = product
        elif previous != product:
            raise InputError(f"map: product id {product.id} is defined twice with different data")
    pick = {}
    warnings = []
    for pid, product in products.items():
        cell = grid.index(product.x, product.y)
        if grid.is_open(cell):
            access = [cell]
        else:
            # A shelf is picked from an adjacent walkable cell (first reachable in N, E, S, W order).
            access = [j for j in grid.neighbours_xy(product.x, product.y) if grid.is_open(j)]
        reachable = [c for c in access if dist[c] >= 0]
        if reachable:
            pick[pid] = reachable[0]
        else:
            warnings.append(f"product {pid} ({product.name}) has no reachable pick cell; skipped")
    return Store(grid, start, end, products, pick, warnings)


def load_map(path):
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read map {path!r}: {getattr(exc, 'strerror', None) or exc}") from None
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise InputError(f"map {path!r} is not valid JSON: {exc}") from None
    return parse_map(data)


def read_list(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read list {path!r}: {getattr(exc, 'strerror', None) or exc}") from None


def parse_items(text, store):
    """Parse the customer list ('id:name' per line or comma-separated; bare ids allowed).

    Returns the requested product ids in customer order, duplicates removed.
    """
    ids = []
    for line in text.splitlines():
        for token in line.split(","):
            token = token.strip()
            if not token:
                continue
            if ":" in token:
                pid, name = (part.strip() for part in token.split(":", 1))
            else:
                pid, name = token, None
            if not pid:
                raise InputError(f"list: entry {token!r} has no product id")
            product = store.products.get(pid)
            if product is None:
                raise InputError(f"list: product id {pid} is not in the map")
            if name is not None and name != product.name:
                raise InputError(
                    f"list: product {pid} is named {name!r} in the list but {product.name!r} in the map")
            if pid not in ids:
                ids.append(pid)
    if not ids:
        raise InputError("list: no products requested")
    for pid in ids:
        if pid not in store.pick:
            raise InputError(
                f"list: product {pid} ({store.products[pid].name}) cannot be reached from the start")
    return ids
