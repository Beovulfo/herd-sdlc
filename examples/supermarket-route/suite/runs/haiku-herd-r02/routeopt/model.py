"""Read a store file (MAP, PRODUCTS, LIST sections). Bad input raises RouteError."""

from __future__ import annotations

from dataclasses import dataclass

SECTIONS = ("MAP", "PRODUCTS", "LIST")
WALL = "#"
MAP_CHARS = frozenset("#.SE")


class RouteError(Exception):
    """Input the optimizer refuses. The message says what to fix."""


@dataclass(frozen=True)
class Product:
    pid: str
    name: str
    row: int
    col: int


@dataclass(frozen=True)
class ListItem:
    pid: str
    name: str | None


@dataclass(frozen=True)
class Store:
    rows: tuple
    start: tuple
    end: tuple
    products: dict

    @property
    def height(self) -> int:
        return len(self.rows)

    @property
    def width(self) -> int:
        return len(self.rows[0])


def _int(text: str) -> int | None:
    try:
        return int(text.strip())
    except ValueError:
        return None


def _lines(text: str) -> list[tuple[int, str]]:
    found = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if line:
            found.append((number, line))
    return found


def _sections(text: str) -> dict[str, list[tuple[int, str]]]:
    sections: dict[str, list] = {}
    current = None
    for number, line in _lines(text):
        name = line.upper()
        if name in SECTIONS:
            if name in sections:
                raise RouteError(f"line {number}: section {name} is given twice")
            current = sections[name] = []
        elif current is None:
            raise RouteError(
                f"line {number}: text before the first section (MAP, PRODUCTS, LIST): {line!r}"
            )
        else:
            current.append((number, line))
    return sections


def _map(entries):
    if not entries:
        raise RouteError("MAP section is empty")
    width = len(entries[0][1])
    starts, ends = [], []
    for row_index, (number, row) in enumerate(entries):
        if len(row) != width:
            raise RouteError(
                f"MAP line {number}: {len(row)} columns, expected {width} (ragged map)"
            )
        for col, ch in enumerate(row):
            if ch not in MAP_CHARS:
                raise RouteError(
                    f"MAP line {number}, column {col + 1}: unknown character {ch!r} (use # . S E)"
                )
            if ch == "S":
                starts.append((row_index, col))
            elif ch == "E":
                ends.append((row_index, col))
    if len(starts) != 1:
        raise RouteError(f"MAP needs exactly one S (start), found {len(starts)}")
    if len(ends) != 1:
        raise RouteError(f"MAP needs exactly one E (checkout), found {len(ends)}")
    return tuple(row for _, row in entries), starts[0], ends[0]


def _products(entries, height: int, width: int) -> dict:
    products: dict[str, Product] = {}
    for index, (number, line) in enumerate(entries):
        parts = line.split(":")
        if index == 0 and len(parts) >= 4 and _int(parts[-2]) is None and _int(parts[-1]) is None:
            continue  # header line such as id:name:row:col
        if len(parts) < 4:
            raise RouteError(f"PRODUCTS line {number}: expected id:short-name:row:col, got {line!r}")
        pid = parts[0].strip()
        name = ":".join(parts[1:-2]).strip()
        row, col = _int(parts[-2]), _int(parts[-1])
        if not pid:
            raise RouteError(f"PRODUCTS line {number}: empty product id")
        if not name:
            raise RouteError(f"PRODUCTS line {number}: product {pid} has no short name")
        if row is None or col is None:
            raise RouteError(f"PRODUCTS line {number}: row and col must be whole numbers")
        if not (0 <= row < height and 0 <= col < width):
            raise RouteError(
                f"PRODUCTS line {number}: product {pid} at {row},{col} is outside the "
                f"{height}x{width} map"
            )
        product = Product(pid, name, row, col)
        old = products.get(pid)
        if old is None:
            products[pid] = product
        elif old != product:
            raise RouteError(
                f"PRODUCTS line {number}: product id {pid} is given twice with different data"
            )
    return products


def _list(entries, products: dict) -> list[ListItem]:
    items: list[ListItem] = []
    seen: set[str] = set()
    for number, line in entries:
        for piece in line.split(","):
            text = piece.strip()
            if not text:
                continue
            pid, sep, name = text.partition(":")
            pid = pid.strip()
            name = name.strip() if sep else None
            if not pid:
                raise RouteError(f"LIST line {number}: empty product id in {text!r}")
            if pid not in products:
                raise RouteError(f"LIST line {number}: unknown product id {pid}")
            if pid in seen:
                raise RouteError(
                    f"LIST line {number}: product {pid} is listed twice (one product, one pick)"
                )
            if name is not None and name != products[pid].name:
                raise RouteError(
                    f"LIST line {number}: product {pid} is {name!r} in the list "
                    f"but {products[pid].name!r} on the map"
                )
            seen.add(pid)
            items.append(ListItem(pid, name))
    return items


def parse_store(text: str, list_text: str | None = None) -> tuple[Store, list[ListItem]]:
    """Parse a store file. list_text, when given, replaces the LIST section."""
    if not text.strip():
        raise RouteError("store file is empty")
    sections = _sections(text)
    for name in ("MAP", "PRODUCTS"):
        if name not in sections:
            raise RouteError(f"missing section {name}")
    rows, start, end = _map(sections["MAP"])
    products = _products(sections["PRODUCTS"], len(rows), len(rows[0]))
    if list_text is not None:
        entries = _lines(list_text)
        if not entries:
            raise RouteError("list file is empty")
    elif "LIST" in sections:
        entries = sections["LIST"]
    else:
        raise RouteError("missing section LIST (or give the customer list with --list FILE)")
    items = _list(entries, products)
    return Store(rows, start, end, products), items
