"""Choosing the picking order and the cell each product is taken from.

Model: the picker starts at `start`, visits each requested product once (in some order), takes
it from one of its access cells (the product's own cell if walkable, else a walkable neighbour),
and walks back to `start`. Cost = number of moves. Time = moves * step_seconds + picks * pick_seconds,
so minimising moves also minimises time.

Exact for up to EXACT_LIMIT products (Held-Karp over products and access cells).
Above that: nearest-neighbour plus 2-opt over one access cell per product (nearest to start)."""
from dataclasses import dataclass, field

from routeopt.grid import INF, Grid
from routeopt.model import RouteError

EXACT_LIMIT = 10


@dataclass
class Stop:
    id: str
    name: str
    access: list  # candidate cells (indices) to pick from


@dataclass
class Plan:
    grid: Grid
    start: int
    stops: list
    mode: str  # "exact" or "nearest"
    from_start: list = field(default_factory=list)  # distances from start, -1 unreachable
    _cache: dict = field(default_factory=dict)
    _targets: set = field(default_factory=set)

    def dist(self, a, b):
        if a == b:
            return 0
        found = self._cache.get(a)
        if found is None:
            found = self.grid.distances_to(a, self._targets)
            self._cache[a] = found
        return found.get(b, INF)


def build_plan(map_data, requested):
    """requested: [(id, name or None)] with duplicates already merged, in list order."""
    grid = Grid(map_data.grid)
    start = grid.index(map_data.start)
    from_start = grid.distances_from(start)
    stops = []
    for pid, name in requested:
        product = map_data.products.get(pid)
        if product is None:
            raise RouteError(f"unknown product id '{pid}': it is not on the map")
        if name is not None and name.casefold() != product.name.casefold():
            raise RouteError(f"product {pid}: list name '{name}' does not match the map name '{product.name}'")
        cells = [c for c in grid.access_cells(grid.index(product.pos)) if from_start[c] >= 0]
        if not cells:
            raise RouteError(f"product {pid} ({product.name}) cannot be reached from the start cell")
        stops.append(Stop(product.id, product.name, cells))
    mode = "exact" if len(stops) <= EXACT_LIMIT else "nearest"
    if mode == "nearest":
        for stop in stops:
            stop.access = [min(stop.access, key=lambda c: from_start[c])]
    plan = Plan(grid, start, stops, mode, from_start)
    plan._targets = {start} | {c for stop in stops for c in stop.access}
    return plan


def route_for_order(plan, order):
    """Best access cells for a fixed visiting order (layered dynamic programme).
    Returns (moves, cells) where cells[k] is the cell used for stop order[k]."""
    start = plan.start
    layers = [[(start, 0, None)]]
    for k in order:
        previous = layers[-1]
        layer = []
        for cell in plan.stops[k].access:
            best = None
            for index, (prev_cell, cost, _) in enumerate(previous):
                value = cost + plan.dist(prev_cell, cell)
                if best is None or value < best[0]:
                    best = (value, index)
            layer.append((cell, best[0], best[1]))
        layers.append(layer)
    best = None
    for index, (cell, cost, _) in enumerate(layers[-1]):
        value = cost + plan.dist(cell, start)
        if best is None or value < best[0]:
            best = (value, index)
    total, index = best
    cells = []
    for level in range(len(layers) - 1, 0, -1):
        cell, _, parent = layers[level][index]
        cells.append(cell)
        index = parent
    cells.reverse()
    return total, cells


def held_karp(plan):
    """Exact best order and access cells. Returns (order, cells)."""
    k_count = len(plan.stops)
    nodes = [(k, cell) for k, stop in enumerate(plan.stops) for cell in stop.access]
    size = len(nodes)
    pair = [[plan.dist(nodes[x][1], nodes[y][1]) for y in range(size)] for x in range(size)]
    first = [plan.dist(plan.start, nodes[x][1]) for x in range(size)]
    last = first  # distance back to start is the same as from start (undirected grid)
    by_stop = [[n for n in range(size) if nodes[n][0] == k] for k in range(k_count)]
    table = [dict() for _ in range(1 << k_count)]  # mask -> {node: (cost, previous node)}
    for n in range(size):
        table[1 << nodes[n][0]][n] = (first[n], None)
    for mask in range(1, 1 << k_count):
        for n, (cost, _) in table[mask].items():
            for k in range(k_count):
                if mask >> k & 1:
                    continue
                target = table[mask | 1 << k]
                for m in by_stop[k]:
                    value = cost + pair[n][m]
                    old = target.get(m)
                    if old is None or value < old[0]:
                        target[m] = (value, n)
    full = (1 << k_count) - 1
    best = None
    for n, (cost, _) in table[full].items():
        value = cost + last[n]
        if best is None or value < best[0]:
            best = (value, n)
    node = best[1]
    mask = full
    chain = []
    while node is not None:
        chain.append(node)
        previous = table[mask][node][1]
        mask ^= 1 << nodes[node][0]
        node = previous
    chain.reverse()
    return [nodes[n][0] for n in chain], [nodes[n][1] for n in chain]


def nearest_then_two_opt(plan):
    """Heuristic for long lists: one access cell per product. Starts from the nearest-neighbour
    order and from the list order, improves each with 2-opt, and returns the better (order, cells)."""
    count = len(plan.stops)
    candidates = []
    remaining = set(range(count))
    order, here = [], plan.start
    while remaining:
        k = min(remaining, key=lambda j: (plan.dist(here, plan.stops[j].access[0]), j))
        order.append(k)
        remaining.discard(k)
        here = plan.stops[k].access[0]
    candidates.append(order)
    candidates.append(list(range(count)))

    def cost(seq):
        return route_for_order(plan, seq)[0]

    best = None
    for seq in candidates:
        seq = list(seq)
        current = cost(seq)
        improved = True
        while improved:
            improved = False
            for i in range(count - 1):
                for j in range(i + 1, count):
                    trial = seq[:i] + seq[i:j + 1][::-1] + seq[j + 1:]
                    value = cost(trial)
                    if value < current:
                        seq, current = trial, value
                        improved = True
        if best is None or current < best[0]:
            best = (current, seq)
    seq = best[1]
    return seq, route_for_order(plan, seq)[1]


def best_route(plan):
    """Returns (order, cells): the optimized visiting order and access cells."""
    if plan.mode == "exact":
        return held_karp(plan)
    return nearest_then_two_opt(plan)
