"""Parse a supermarket map, a product list and refuse what cannot be served.

Map file format (text):

    [map]
    S.#.E
    ...
    [products]
    1:milk@0,3
    [list]
    1:milk
    2:eggs

Grid characters: '#' obstacle or shelf, '.' floor, 'S' start, 'E' exit/checkout.
A product on a floor cell is picked by standing on it.
A product on a '#' cell is picked from an adjacent walkable cell.
"""
import re

WALKABLE = frozenset(".SE")
GRID_CHARS = frozenset("#.SE")
ENTRY = re.compile(r"^\s*([^:@\s]+)\s*:\s*(.+?)\s*@\s*(-?\d+)\s*,\s*(-?\d+)\s*$")
HEADER = re.compile(r"^\s*\[(\w+)\]\s*$")
KNOWN_SECTIONS = ("map", "products", "list")


class RouteError(Exception):
    """A refusal: the input cannot be served. The message says why."""


class Product:
    __slots__ = ("id", "name", "row", "col")

    def __init__(self, pid, name, row, col):
        self.id = pid
        self.name = name
        self.row = row
        self.col = col


class Store:
    def __init__(self, rows, products, start, exit_):
        self.rows = rows
        self.height = len(rows)
        self.width = len(rows[0])
        self.products = products
        self.start = start
        self.exit = exit_
        self.walk = [ch in WALKABLE for row in rows for ch in row]
        self.bfs_cache = {}

    def index(self, row, col):
        return row * self.width + col


def parse_sections(text, source="input"):
    """Split text into sections. Returns {name: [(line_number, line), ...]}.

    Lines before any header go to the "_bare" section (a list file may have no header).
    """
    sections = {}
    current = None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        match = HEADER.match(line)
        if match:
            name = match.group(1).lower()
            if name not in KNOWN_SECTIONS:
                raise RouteError(f"{source}: line {number}: unknown section [{match.group(1)}]")
            current = sections.setdefault(name, [])
            continue
        if current is None:
            current = sections.setdefault("_bare", [])
        current.append((number, line))
    return sections


def parse_store(text, source="map"):
    sections = parse_sections(text, source)
    if "map" not in sections:
        raise RouteError(f"{source}: missing [map] section")
    if "products" not in sections:
        raise RouteError(f"{source}: missing [products] section")
    grid = [row for _, row in sections["map"]]
    if not grid:
        raise RouteError(f"{source}: the [map] section has no grid rows")
    width = max(len(row) for row in grid)
    rows = []
    for r, row in enumerate(grid):
        for c, ch in enumerate(row):
            if ch not in GRID_CHARS:
                raise RouteError(f"map: unknown character {ch!r} at row {r}, col {c}")
        rows.append(row.ljust(width, "#"))
    height = len(rows)
    starts = [(r, c) for r, row in enumerate(rows) for c, ch in enumerate(row) if ch == "S"]
    exits = [(r, c) for r, row in enumerate(rows) for c, ch in enumerate(row) if ch == "E"]
    if len(starts) != 1:
        raise RouteError(f"map: need exactly one S (start), found {len(starts)}")
    if len(exits) != 1:
        raise RouteError(f"map: need exactly one E (exit), found {len(exits)}")

    products = {}
    for number, line in sections["products"]:
        match = ENTRY.match(line)
        if not match:
            raise RouteError(
                f"products: line {number}: malformed entry {line!r}, expected ID:short name@row,col")
        pid, name = match.group(1), match.group(2).strip()
        row, col = int(match.group(3)), int(match.group(4))
        if not (0 <= row < height and 0 <= col < width):
            raise RouteError(f"products: {pid} at {row},{col} is outside the map")
        old = products.get(pid)
        if old is None:
            products[pid] = Product(pid, name, row, col)
        elif (old.name, old.row, old.col) != (name, row, col):
            raise RouteError(f"products: id {pid} is given twice with different data")
    return Store(rows, products, starts[0], exits[0])


def parse_list(text, store, source="list"):
    """Return the requested product ids in list order (duplicates collapsed).

    Accepted: one 'id:short name' per line, a comma-separated line, or ids only.
    """
    sections = parse_sections(text, source)
    if "list" in sections:
        lines = sections["list"]
    elif "_bare" in sections:
        lines = sections["_bare"]
    else:
        raise RouteError(f"{source}: missing [list] section")
    entries = []
    for number, line in lines:
        for token in line.split(","):
            token = token.strip()
            if not token:
                continue
            pid, sep, name = token.partition(":")
            pid = pid.strip()
            name = name.strip() if sep else None
            if not pid:
                raise RouteError(f"{source}: line {number}: missing id in {token!r}")
            entries.append((number, pid, name))
    if not entries:
        raise RouteError(f"{source}: the list is empty")
    ids = []
    for number, pid, name in entries:
        product = store.products.get(pid)
        if product is None:
            raise RouteError(f"{source}: line {number}: unknown product id {pid!r}")
        if name is not None and name != product.name:
            raise RouteError(
                f"{source}: line {number}: id {pid} is '{product.name}' on the map, not '{name}'")
        if pid not in ids:
            ids.append(pid)
    return ids
