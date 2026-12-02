"""Read the supermarket map and the shopping list. Refuse what cannot be served.

Map file format::

    GRID
    #######
    S.....#      # shelf or obstacle, . floor, S station (exactly one)
    END
    PRODUCTS
    1:Milk @ 2,2   # <id>:<short name> @ <row>,<col> (0-based, on a # cell)
    LIST           # optional shopping list, same syntax as the list file
    2:Eggs

List file format: one ``<id>:<short name>`` per line, customer's order.
Blank lines are ignored. CRLF line endings are accepted.
"""
import re

from . import grid

WALL = "#"
FLOOR = "."
STATION = "S"
WALKABLE = (FLOOR, STATION)
ALLOWED = (WALL, FLOOR, STATION)

PRODUCT_RE = re.compile(
    r"^(?P<id>[^:@]*):(?P<name>[^@]*)@\s*(?P<row>[+-]?\d+)\s*,\s*(?P<col>[+-]?\d+)$"
)


class InputError(Exception):
    """A map or list that cannot be served. The message is shown to the user."""


class Product:
    __slots__ = ("id", "name", "cell", "access")

    def __init__(self, pid, name, cell):
        self.id = pid
        self.name = name
        self.cell = cell  # flat index of the shelf cell
        self.access = []  # reachable walkable neighbours, sorted

    def label(self):
        return "%s:%s" % (self.id, self.name)


class Store:
    def __init__(self):
        self.height = 0
        self.width = 0
        self.adj = []
        self.station = None
        self.products = {}  # id -> Product, every product in the map
        self.requested = []  # ids in customer order, unique
        self.warnings = []

    def rc(self, cell):
        return divmod(cell, self.width)


def read_text(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except OSError as exc:
        raise InputError("cannot read %s: %s" % (path, exc.strerror or exc))
    except UnicodeDecodeError:
        raise InputError("%s is not a text file" % path)


def _parse_map(text):
    rows, product_lines, list_lines = [], [], None
    state = "start"
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            if state == "grid":
                raise InputError("map line %d: blank row inside GRID" % no)
            continue
        if state == "start":
            if line != "GRID":
                raise InputError("map line %d: expected GRID" % no)
            state = "grid"
        elif state == "grid":
            if line == "END":
                state = "after"
            else:
                rows.append((no, line))
        elif state == "after":
            if line == "PRODUCTS":
                state = "products"
            elif line == "LIST":
                state, list_lines = "list", []
            else:
                raise InputError("map line %d: expected PRODUCTS, LIST or end of file" % no)
        elif state == "products":
            if line == "LIST":
                state, list_lines = "list", []
            else:
                product_lines.append((no, line))
        else:
            list_lines.append((no, line))
    if state == "start":
        raise InputError("map: no GRID block")
    if state == "grid":
        raise InputError("map: GRID block has no END line")
    return rows, product_lines, list_lines


def _build_grid(store, rows):
    if not rows:
        raise InputError("map: GRID block is empty")
    width = len(rows[0][1])
    for no, row in rows:
        if len(row) != width:
            raise InputError(
                "map line %d: row has %d cells, expected %d" % (no, len(row), width)
            )
        for ch in row:
            if ch not in ALLOWED:
                raise InputError("map line %d: unknown character %r (use # . S)" % (no, ch))
    stations = [
        (r, c) for r, (_, row) in enumerate(rows) for c, ch in enumerate(row) if ch == STATION
    ]
    if len(stations) != 1:
        raise InputError("map: expected exactly one S (station), found %d" % len(stations))
    store.height, store.width = len(rows), width
    cells = "".join(row for _, row in rows)
    store.station = stations[0][0] * width + stations[0][1]
    store.cells = cells
    adj = [[] for _ in range(len(cells))]
    for r in range(store.height):
        for c in range(width):
            if cells[r * width + c] not in WALKABLE:
                continue
            for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                if 0 <= nr < store.height and 0 <= nc < width:
                    if cells[nr * width + nc] in WALKABLE:
                        adj[r * width + c].append(nr * width + nc)
    store.adj = adj


def _neighbours(store, cell):
    r, c = store.rc(cell)
    out = []
    for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
        if 0 <= nr < store.height and 0 <= nc < store.width:
            out.append(nr * store.width + nc)
    return out


def _build_products(store, product_lines):
    for no, line in product_lines:
        match = PRODUCT_RE.match(line)
        if not match:
            raise InputError("map line %d: expected <id>:<short name> @ <row>,<col>" % no)
        pid = match.group("id").strip()
        name = match.group("name").strip()
        if not pid:
            raise InputError("map line %d: empty product id" % no)
        if not name:
            raise InputError("map line %d: empty short name for id %s" % (no, pid))
        r, c = int(match.group("row")), int(match.group("col"))
        if not (0 <= r < store.height and 0 <= c < store.width):
            raise InputError("map line %d: product %s at %d,%d is outside the grid" % (no, pid, r, c))
        cell = r * store.width + c
        if store.cells[cell] != WALL:
            raise InputError(
                "map line %d: product %s sits on a walkable cell, expected a # cell" % (no, pid)
            )
        new = Product(pid, name, cell)
        old = store.products.get(pid)
        if old is not None:
            if (old.name, old.cell) == (new.name, new.cell):
                continue  # exact duplicate line, accepted once
            raise InputError(
                "map line %d: id %s given twice with different data (%s and %s)"
                % (no, pid, old.label(), new.label())
            )
        store.products[pid] = new
    reach = grid.reachable(store.adj, store.station)
    for product in store.products.values():
        product.access = sorted(n for n in _neighbours(store, product.cell) if n in reach)


def _parse_list(store, text_lines):
    requested = []
    for no, line in text_lines:
        if ":" not in line:
            raise InputError("list line %d: expected <id>:<short name>, got %r" % (no, line))
        pid, name = (part.strip() for part in line.split(":", 1))
        if not pid:
            raise InputError("list line %d: empty product id" % no)
        product = store.products.get(pid)
        if product is None:
            raise InputError("list line %d: product id %s is not in the map" % (no, pid))
        if name != product.name:
            raise InputError(
                "list line %d: id %s is %r in the map, not %r" % (no, pid, product.name, name)
            )
        if pid not in requested:
            requested.append(pid)
    for pid in requested:
        if not store.products[pid].access:
            raise InputError(
                "product %s cannot be reached from the station" % store.products[pid].label()
            )
    return requested


def build_store(map_text, list_text=None):
    """Build a Store from map text and optional list text (list text wins over a LIST block)."""
    rows, product_lines, map_list = _parse_map(map_text)
    store = Store()
    _build_grid(store, rows)
    _build_products(store, product_lines)
    if list_text is not None:
        list_lines = _numbered(list_text)
    elif map_list is not None:
        list_lines = map_list
    else:
        raise InputError("no shopping list: give --list or add a LIST block to the map")
    store.requested = _parse_list(store, list_lines)
    for pid, product in store.products.items():
        if not product.access and pid not in store.requested:
            store.warnings.append(
                "skipped unreachable product %s (not requested)" % product.label()
            )
    return store


def _numbered(text):
    out = []
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if line:
            out.append((no, line))
    return out


def load_store(map_path, list_path=None):
    """Read the files and build the Store. Raises InputError for anything it cannot serve."""
    map_text = read_text(map_path)
    list_text = read_text(list_path) if list_path is not None else None
    return build_store(map_text, list_text)
