"""Reading the map and the shopping list. Every refusal is a RouteError with one plain sentence."""
import json
import re
from dataclasses import dataclass


class RouteError(Exception):
    """A refusal: the CLI prints the message on stderr and exits 2. No traceback."""


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    pos: tuple  # (row, col)


@dataclass(frozen=True)
class MapData:
    grid: tuple  # rows of '#' (blocked) and '.' (walkable)
    start: tuple  # (row, col), walkable
    products: dict  # id -> Product


def _pair(value, what):
    if not (isinstance(value, list) and len(value) == 2 and all(type(x) is int for x in value)):
        raise RouteError(f"{what} must be [row, col] with two integers")
    return (value[0], value[1])


def parse_map(data, source):
    if not isinstance(data, dict):
        raise RouteError(f"{source}: the top level must be a JSON object")
    grid = data.get("grid")
    if not isinstance(grid, list) or not grid or not all(isinstance(row, str) for row in grid):
        raise RouteError(f"{source}: 'grid' must be a non-empty list of strings")
    width = len(grid[0])
    if width == 0 or any(len(row) != width for row in grid):
        raise RouteError(f"{source}: all grid rows must be non-empty and of equal length")
    if any(ch not in "#." for row in grid for ch in row):
        raise RouteError(f"{source}: the grid may contain only '#' (blocked) and '.' (walkable)")
    rows = len(grid)

    def inside(cell):
        return 0 <= cell[0] < rows and 0 <= cell[1] < width

    start = _pair(data.get("start"), f"{source}: 'start'")
    if not inside(start) or grid[start[0]][start[1]] != ".":
        raise RouteError(f"{source}: start {list(start)} must be a walkable cell inside the grid")
    raw = data.get("products")
    if not isinstance(raw, list):
        raise RouteError(f"{source}: 'products' must be a list")
    products = {}
    for k, item in enumerate(raw):
        if not isinstance(item, dict):
            raise RouteError(f"{source}: product number {k} must be an object")
        pid, name = item.get("id"), item.get("name")
        if not isinstance(pid, str) or not pid.strip():
            raise RouteError(f"{source}: product number {k} needs a non-empty string 'id'")
        if not isinstance(name, str) or not name.strip():
            raise RouteError(f"{source}: product {pid} needs a non-empty string 'name'")
        pos = _pair(item.get("pos"), f"{source}: product {pid} 'pos'")
        if not inside(pos):
            raise RouteError(f"{source}: product {pid} at {list(pos)} is outside the grid")
        product = Product(pid.strip(), name.strip(), pos)
        old = products.get(product.id)
        if old is None:
            products[product.id] = product
        elif old != product:
            raise RouteError(f"{source}: product id {product.id} is given twice with different data")
    return MapData(tuple(grid), start, products)


def load_map(path):
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        raise RouteError(f"cannot read map file {path}: {exc.strerror}") from None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RouteError(f"map file {path} is not valid JSON: {exc.msg} at line {exc.lineno}") from None
    return parse_map(data, f"map file {path}")


def parse_list(text, source):
    """Entries 'id:short name', separated by newlines or commas. Returns [(id, name or None)]."""
    entries = []
    for raw in re.split(r"[\n,]", text):
        raw = raw.strip()
        if not raw:
            continue
        if ":" in raw:
            pid, name = (part.strip() for part in raw.split(":", 1))
            name = name or None
        else:
            pid, name = raw, None
        if not pid:
            raise RouteError(f"{source}: entry '{raw}' has no product id")
        entries.append((pid, name))
    if not entries:
        raise RouteError(f"{source}: the shopping list is empty")
    return entries


def load_list(path):
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        raise RouteError(f"cannot read list file {path}: {exc.strerror}") from None
    return parse_list(text, f"list file {path}")
