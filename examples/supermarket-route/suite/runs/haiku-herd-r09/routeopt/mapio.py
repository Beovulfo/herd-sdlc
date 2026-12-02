"""Reading the supermarket map and the customer list.

Map file format (text, UTF-8, LF or CRLF):

    [grid]
    #########
    #S......#
    #########

    [products]
    SKU1:Milk @ 1,6
    SKU2:Bread @ 1,2

    [list]            <- optional
    SKU1:Milk

Grid cells: '#' blocked (shelf), '.' floor, 'S' start/checkout (exactly one).
Rows and columns are 0-based, row 0 at the top.
"""

import re
from dataclasses import dataclass

SECTIONS = ("grid", "products", "list")
CELL_CHARS = "#.S"
WALKABLE_CHARS = ".S"

PRODUCT_RE = re.compile(
    r"^(?P<pid>[^:@]*?)\s*:\s*(?P<name>[^:@]*?)\s*@\s*(?P<row>[-+]?\d+)\s*,\s*(?P<col>[-+]?\d+)$"
)


class InputError(Exception):
    """A map or list the tool refuses. The message is shown to the user as is."""


@dataclass(frozen=True)
class Product:
    pid: str
    name: str
    row: int
    col: int


@dataclass
class Store:
    rows: int
    cols: int
    grid: list          # list of str, one per row
    start: tuple        # (row, col) of 'S'
    products: dict      # pid -> Product


def _lines(text):
    return text.splitlines()


def parse_map(text):
    """Parse the map text into a Store. Raises InputError on any problem."""
    sections = {}
    current = None
    for lineno, raw in enumerate(_lines(text), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1].strip().lower()
            if name not in SECTIONS:
                raise InputError(f"map line {lineno}: unknown section [{name}]")
            if name in sections:
                raise InputError(f"map line {lineno}: section [{name}] given twice")
            sections[name] = []
            current = name
            continue
        if current is None:
            raise InputError(f"map line {lineno}: text before the first section")
        sections[current].append((lineno, line))

    if "grid" not in sections:
        raise InputError("map: no [grid] section")
    grid_lines = sections["grid"]
    if not grid_lines:
        raise InputError("map: [grid] is empty")

    width = len(grid_lines[0][1])
    for lineno, line in grid_lines:
        if len(line) != width:
            raise InputError(f"map line {lineno}: grid row has {len(line)} cells, expected {width}")
        for ch in line:
            if ch not in CELL_CHARS:
                raise InputError(f"map line {lineno}: unknown grid cell '{ch}' (use # . S)")
    grid = [line for _, line in grid_lines]
    rows, cols = len(grid), width

    starts = [(r, c) for r, line in enumerate(grid) for c, ch in enumerate(line) if ch == "S"]
    if len(starts) != 1:
        raise InputError(f"map: the grid needs exactly one S, found {len(starts)}")

    products = {}
    for lineno, line in sections.get("products", []):
        m = PRODUCT_RE.match(line)
        if not m:
            raise InputError(f"map line {lineno}: expected 'id:short name @ row,col', got '{line}'")
        pid = m.group("pid").strip()
        name = m.group("name").strip()
        if not pid or not name:
            raise InputError(f"map line {lineno}: product id and short name must not be empty")
        row, col = int(m.group("row")), int(m.group("col"))
        if not (0 <= row < rows and 0 <= col < cols):
            raise InputError(f"map line {lineno}: position {row},{col} is outside the {rows}x{cols} grid")
        product = Product(pid, name, row, col)
        if pid in products:
            if products[pid] != product:
                raise InputError(f"map line {lineno}: id '{pid}' is already used with different data")
            continue
        products[pid] = product

    return Store(rows, cols, grid, starts[0], products)


def parse_list_lines(text, source="list"):
    """Return [(pid, name or None)] in the customer's order. Refuses malformed lines."""
    entries = []
    for lineno, raw in enumerate(_lines(text), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("["):
            raise InputError(f"{source} line {lineno}: section headers are not allowed here")
        for item in line.split(","):
            item = item.strip()
            if not item:
                raise InputError(f"{source} line {lineno}: empty item")
            if ":" in item:
                pid, name = (part.strip() for part in item.split(":", 1))
                if not pid or not name:
                    raise InputError(f"{source} line {lineno}: expected 'id:short name', got '{item}'")
                entries.append((pid, name))
            else:
                entries.append((item, None))
    return entries


def resolve_list(entries, store):
    """Check list entries against the map. Returns the requested Products, first-seen order."""
    ordered = []
    seen = set()
    for pid, name in entries:
        if pid not in store.products:
            raise InputError(f"list: unknown product id '{pid}'")
        product = store.products[pid]
        if name is not None and name != product.name:
            raise InputError(
                f"list: '{pid}' is named '{name}' in the list but '{product.name}' in the map"
            )
        if pid in seen:
            continue
        seen.add(pid)
        ordered.append(product)
    if not ordered:
        raise InputError("list: no products requested")
    return ordered


def _read(path, what):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except FileNotFoundError:
        raise InputError(f"{what} file not found: {path}")
    except UnicodeDecodeError:
        raise InputError(f"{what} file is not UTF-8 text: {path}")
    except OSError as exc:
        raise InputError(f"cannot read {what} file {path}: {exc.strerror}")


def load_store(map_path):
    return parse_map(_read(map_path, "map"))


def load_requested(store, map_path, list_path=None):
    """Requested products from --list FILE, else from the map's [list] section."""
    if list_path is not None:
        entries = parse_list_lines(_read(list_path, "list"), source="list")
    else:
        text = _read(map_path, "map")
        sections = _map_sections(text)
        if "list" not in sections:
            raise InputError("no list: give --list FILE or add a [list] section to the map")
        entries = parse_list_lines("\n".join(line for _, line in sections["list"]), source="map [list]")
    return resolve_list(entries, store)


def _map_sections(text):
    sections = {}
    current = None
    for lineno, raw in enumerate(_lines(text), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1].strip().lower()
            sections.setdefault(current, [])
            continue
        if current is not None:
            sections[current].append((lineno, line))
    return sections
