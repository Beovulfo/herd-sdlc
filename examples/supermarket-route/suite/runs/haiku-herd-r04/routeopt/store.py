"""Read a supermarket map and a shopping list. Refuse what cannot give an answer."""

from __future__ import annotations

from dataclasses import dataclass

WALL = "#"
FLOOR = "."
START = "S"
SEPARATOR = "---"
# Order in which a product on a shelf is reached: up, down, left, right.
NEIGHBOUR_ORDER = ((-1, 0), (1, 0), (0, -1), (0, 1))


class RouteError(Exception):
    """An input that cannot give an answer. The message is shown to the user as is."""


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
    walk: list  # walk[row * cols + col] is True for a walkable cell
    start: int  # flat index of the S cell
    products: dict  # pid -> Product, every product the map lists

    def index(self, row: int, col: int) -> int:
        return row * self.cols + col

    def neighbours(self, cell: int):
        row, col = divmod(cell, self.cols)
        for dr, dc in NEIGHBOUR_ORDER:
            nr, nc = row + dr, col + dc
            if 0 <= nr < self.rows and 0 <= nc < self.cols:
                yield nr * self.cols + nc


def parse_map(text: str, source: str = "map") -> Store:
    """Parse grid lines, a '---' line, then one 'ID:short name:row,col' line per product."""
    lines = text.split("\n")
    stripped = [line.strip() for line in lines]
    if SEPARATOR not in stripped:
        raise RouteError(f"{source}: no '---' line between the grid and the product lines")
    k = stripped.index(SEPARATOR)

    grid = [line.rstrip() for line in lines[:k]]
    while grid and not grid[-1]:
        grid.pop()
    if not grid:
        raise RouteError(f"{source}: the grid is empty")

    rows = len(grid)
    cols = len(grid[0])
    allowed = {WALL, FLOOR, START}
    start_cells = []
    for n, line in enumerate(grid, 1):
        if len(line) != cols:
            raise RouteError(f"{source} line {n}: grid row has {len(line)} cells, expected {cols}")
        bad = sorted(set(line) - allowed)
        if bad:
            raise RouteError(f"{source} line {n}: unknown grid character {bad[0]!r}; use '#', '.' or 'S'")
        for c, ch in enumerate(line):
            if ch == START:
                start_cells.append((n - 1, c))
    if len(start_cells) != 1:
        raise RouteError(f"{source}: need exactly one 'S' in the grid, found {len(start_cells)}")

    store = Store(
        rows=rows,
        cols=cols,
        walk=[ch != WALL for row in grid for ch in row],
        start=0,
        products={},
    )
    sr, sc = start_cells[0]
    store.start = store.index(sr, sc)

    for n, raw in enumerate(lines[k + 1:], start=k + 2):
        line = raw.strip()
        if not line:
            continue
        try:
            pid_part, rest = line.split(":", 1)
            name, coords = rest.rsplit(":", 1)
            r_text, c_text = coords.split(",")
            row, col = int(r_text), int(c_text)
        except ValueError:
            raise RouteError(f"{source} line {n}: expected ID:short name:row,col, got {line!r}")
        pid = pid_part.strip()
        name = name.strip()
        if not pid or not name:
            raise RouteError(f"{source} line {n}: the ID and the short name must not be empty")
        if not (0 <= row < rows and 0 <= col < cols):
            raise RouteError(f"{source} line {n}: {pid} at {row},{col} is outside the {rows}x{cols} grid")
        if pid in store.products:
            raise RouteError(f"{source} line {n}: product ID {pid} is listed twice in the map")
        store.products[pid] = Product(pid, name, row, col)
    return store


def parse_list(text: str, products: dict, source: str = "list") -> list:
    """Return the requested product IDs in the order given. A repeated ID is picked twice."""
    pids = []
    for n, raw in enumerate(text.split("\n"), 1):
        for part in raw.split(","):
            entry = part.strip()
            if not entry:
                continue
            if ":" not in entry:
                raise RouteError(f"{source} line {n}: expected id:short name, got {entry!r}")
            pid, name = (x.strip() for x in entry.split(":", 1))
            if not pid or not name:
                raise RouteError(f"{source} line {n}: the ID and the short name must not be empty")
            if pid not in products:
                raise RouteError(f"{source} line {n}: unknown product ID {pid!r}")
            if name != products[pid].name:
                raise RouteError(
                    f"{source} line {n}: short name {name!r} does not match the map's "
                    f"{products[pid].name!r} for {pid}"
                )
            pids.append(pid)
    if not pids:
        raise RouteError(f"{source}: the list is empty")
    return pids


def read_text(path: str) -> str:
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except FileNotFoundError:
        raise RouteError(f"file not found: {path}")
    except OSError as exc:
        raise RouteError(f"cannot read {path}: {exc.strerror or exc}")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise RouteError(f"{path} is not UTF-8 text")
    return text.replace("\r\n", "\n").replace("\r", "\n")
