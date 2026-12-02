"""Read a store file (MAP, PRODUCTS and LIST sections) and the requested list."""
from dataclasses import dataclass

SECTIONS = ("MAP", "PRODUCTS", "LIST")
CELLS = ".S#"  # floor, start/packing cell, shelf or wall


class RouteError(Exception):
    """A refusal: its message goes to stderr, exit 1, no traceback."""


@dataclass(frozen=True)
class Product:
    pid: str
    name: str
    cell: tuple  # (row, col) on the MAP


@dataclass
class Store:
    rows: list
    start: tuple
    products: dict  # pid -> Product


def _split_sections(text):
    found = {}
    current = None
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        if line in SECTIONS:
            if line in found:
                raise RouteError(f"line {lineno}: section {line} appears twice")
            found[line] = []
            current = line
        elif current is None:
            raise RouteError(f"line {lineno}: text before the MAP section")
        else:
            found[current].append((lineno, line))
    return found


def parse_store(text):
    """Return (store, list_lines). list_lines is None when there is no LIST section."""
    sections = _split_sections(text)
    for needed in ("MAP", "PRODUCTS"):
        if needed not in sections:
            raise RouteError(f"no {needed} section")
    map_lines = sections["MAP"]
    if not map_lines:
        raise RouteError("the MAP section is empty")
    width = len(map_lines[0][1])
    rows = []
    for lineno, row in map_lines:
        if len(row) != width:
            raise RouteError(f"line {lineno}: MAP row has {len(row)} cells, expected {width}")
        for ch in row:
            if ch not in CELLS:
                raise RouteError(f"line {lineno}: MAP cell {ch!r} is not S, . or #")
        rows.append(row)
    starts = [(r, c) for r, row in enumerate(rows) for c, ch in enumerate(row) if ch == "S"]
    if len(starts) != 1:
        raise RouteError(f"the MAP needs exactly one S (start), found {len(starts)}")
    products = {}
    for lineno, line in sections["PRODUCTS"]:
        head, at, loc = line.rpartition("@")
        pid, colon, name = head.partition(":")
        pid, name = pid.strip(), name.strip()
        if not (at and colon and pid and name):
            raise RouteError(f"line {lineno}: product line must read id:short name@row,col")
        try:
            r, c = (int(v) for v in loc.split(","))
        except ValueError:
            raise RouteError(f"line {lineno}: location {loc.strip()!r} must read row,col") from None
        if not (0 <= r < len(rows) and 0 <= c < width):
            raise RouteError(f"line {lineno}: product {pid} is off the MAP at {r},{c}")
        product = Product(pid, name, (r, c))
        old = products.get(pid)
        if old is None:
            products[pid] = product
        elif old != product:
            raise RouteError(f"line {lineno}: product {pid} is given twice with different data")
    store = Store(rows, starts[0], products)
    list_lines = sections["LIST"] if "LIST" in sections else None
    return store, list_lines


def read_list_file(text):
    """Lines of a --list file, without blanks and without a LIST header."""
    lines = []
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if line and line != "LIST":
            lines.append((lineno, line))
    return lines


def parse_list(lines, store):
    """Return the requested product ids in list order. A repeated id appears again."""
    by_name = {}
    for product in store.products.values():
        by_name.setdefault(product.name, []).append(product.pid)
    entries = []
    for lineno, line in lines:
        for part in line.split(","):
            part = part.strip()
            if not part:
                continue
            if ":" in part:
                pid, _, name = part.partition(":")
                pid, name = pid.strip(), name.strip()
                if pid not in store.products:
                    raise RouteError(f"line {lineno}: product {pid} is not in the MAP")
                if name and name != store.products[pid].name:
                    raise RouteError(
                        f"line {lineno}: product {pid} is {store.products[pid].name!r} "
                        f"in the MAP, not {name!r}"
                    )
                entries.append(pid)
            elif part in store.products:
                entries.append(part)
            elif part in by_name and len(by_name[part]) == 1:
                entries.append(by_name[part][0])
            elif part in by_name:
                raise RouteError(
                    f"line {lineno}: name {part!r} matches {len(by_name[part])} products; give the id"
                )
            else:
                raise RouteError(f"line {lineno}: {part!r} is not in the MAP")
    if not entries:
        raise RouteError("the list is empty")
    return entries
