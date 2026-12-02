"""Parse the store map and the customer list; BFS distances on the grid."""
from dataclasses import dataclass

WALL = "#"


class RouteError(Exception):
    """A refusal: the input cannot be served. The message says why."""


@dataclass(frozen=True)
class Product:
    pid: str
    name: str
    x: int
    y: int


class Store:
    def __init__(self, width, height, cells, start, end, products):
        self.w = width
        self.h = height
        self.cells = cells        # one char per cell, row-major
        self.start = start        # flat index of S
        self.end = end            # flat index of E
        self.products = products  # pid -> Product

    def xy(self, i):
        return i % self.w, i // self.w

    def index(self, x, y):
        return y * self.w + x

    def neighbours(self, i):
        """Walkable 4-neighbours of flat index i."""
        x, y = i % self.w, i // self.w
        out = []
        if x > 0:
            out.append(i - 1)
        if x < self.w - 1:
            out.append(i + 1)
        if y > 0:
            out.append(i - self.w)
        if y < self.h - 1:
            out.append(i + self.w)
        return [j for j in out if self.cells[j] != WALL]

    def pick_cells(self, pid):
        """Cells a picker may stand on to take product pid.

        A product on an aisle cell is picked standing there. A product on a
        shelf (wall) cell is picked from any walkable 4-neighbour.
        """
        p = self.products[pid]
        i = self.index(p.x, p.y)
        if self.cells[i] != WALL:
            return [i]
        return self.neighbours(i)


def bfs(store, src):
    """Distance in cells from src to every cell; -1 when not reachable."""
    w = store.w
    n = w * store.h
    cells = store.cells
    dist = [-1] * n
    dist[src] = 0
    frontier = [src]
    d = 0
    while frontier:
        d += 1
        nxt = []
        for i in frontier:
            x = i % w
            if x > 0 and dist[i - 1] < 0 and cells[i - 1] != WALL:
                dist[i - 1] = d
                nxt.append(i - 1)
            if x < w - 1 and dist[i + 1] < 0 and cells[i + 1] != WALL:
                dist[i + 1] = d
                nxt.append(i + 1)
            if i >= w and dist[i - w] < 0 and cells[i - w] != WALL:
                dist[i - w] = d
                nxt.append(i - w)
            if i + w < n and dist[i + w] < 0 and cells[i + w] != WALL:
                dist[i + w] = d
                nxt.append(i + w)
        frontier = nxt
    return dist


class Dist:
    """Cached BFS rows, one per source cell."""

    def __init__(self, store):
        self.store = store
        self._rows = {}

    def row(self, src):
        r = self._rows.get(src)
        if r is None:
            r = bfs(self.store, src)
            self._rows[src] = r
        return r

    def __call__(self, a, b):
        return self.row(a)[b]

    def path(self, a, b):
        """Cells from a to b, both included, along a shortest path."""
        dist = self.row(a)
        if dist[b] < 0:
            raise RouteError("no path between two cells on the route")
        cells = [b]
        cur = b
        while cur != a:
            for nb in self.store.neighbours(cur):
                if dist[nb] == dist[cur] - 1:
                    cur = nb
                    break
            cells.append(cur)
        cells.reverse()
        return cells


def parse_map(text):
    lines = [ln.strip() for ln in text.splitlines()]
    if "GRID" not in lines or "PRODUCTS" not in lines:
        raise RouteError("map: needs a GRID line and a PRODUCTS line")
    gi = lines.index("GRID")
    pi = lines.index("PRODUCTS")
    if pi < gi:
        raise RouteError("map: PRODUCTS comes before GRID")
    if any(ln for ln in lines[:gi]):
        raise RouteError("map: text before the GRID line")
    rows = [ln for ln in lines[gi + 1:pi] if ln]
    if not rows:
        raise RouteError("map: GRID has no rows")
    w = len(rows[0])
    for r, row in enumerate(rows):
        if len(row) != w:
            raise RouteError(f"map: grid row {r} has width {len(row)}, expected {w}")
        bad = sorted(set(row) - set("#.SE"))
        if bad:
            raise RouteError(f"map: unknown grid character {bad[0]!r} in row {r}")
    h = len(rows)
    cells = "".join(rows)
    s_count = cells.count("S")
    e_count = cells.count("E")
    if s_count != 1 or e_count != 1:
        raise RouteError(f"map: needs exactly one S and one E, found {s_count} S and {e_count} E")
    start = cells.index("S")
    end = cells.index("E")

    products = {}
    for ln in lines[pi + 1:]:
        if not ln:
            continue
        parts = [p.strip() for p in ln.split("|")]
        if len(parts) != 4:
            raise RouteError(f"map: product line needs id|name|x|y: {ln!r}")
        pid, name, xs, ys = parts
        if not pid or not name:
            raise RouteError(f"map: product line has an empty id or name: {ln!r}")
        try:
            x, y = int(xs), int(ys)
        except ValueError:
            raise RouteError(f"map: product {pid} has non-integer coordinates: {ln!r}")
        if not (0 <= x < w and 0 <= y < h):
            raise RouteError(f"map: product {pid} at ({x},{y}) is outside the grid")
        p = Product(pid, name, x, y)
        old = products.get(pid)
        if old is None:
            products[pid] = p
        elif old != p:
            raise RouteError(f"map: product id {pid} is given twice with different data")
    return Store(w, h, cells, start, end, products)


def parse_list(text, store):
    """Requested product ids in first-seen order. Repeats collapse to one visit."""
    order = []
    seen = set()
    for raw in text.splitlines():
        for part in raw.split(","):
            part = part.strip()
            if not part:
                continue
            if ":" in part:
                pid, name = (s.strip() for s in part.split(":", 1))
            else:
                pid, name = part, ""
            if not pid:
                raise RouteError(f"list: entry with no product id: {part!r}")
            p = store.products.get(pid)
            if p is None:
                raise RouteError(f"list: unknown product id {pid}")
            if name and name.casefold() != p.name.casefold():
                raise RouteError(
                    f"list: product {pid} is named {name!r} but the map names it {p.name!r}")
            if pid not in seen:
                seen.add(pid)
                order.append(pid)
    if not order:
        raise RouteError("list: no products requested")
    return order
