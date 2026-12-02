"""Route search: the visiting order and the pick cell for each requested product.

Up to EXACT_LIMIT products the search is exact (dynamic programming over subsets).
Above it: nearest neighbour, then 2-opt on the chosen cells, then the pick cells are
re-chosen optimally for that order. Above the limit the result is a heuristic.
"""

from __future__ import annotations

from dataclasses import dataclass

EXACT_LIMIT = 9


@dataclass(frozen=True)
class Item:
    pid: str
    cells: tuple  # reachable pick cells (flat indices), never empty


def optimize(grid, start: int, end: int, items: list[Item]) -> list[tuple[str, int]]:
    """Return the best stops as (product id, pick cell), in visiting order."""
    if not items:
        return []
    if len(items) <= EXACT_LIMIT:
        return _exact(grid, start, end, items)
    return _heuristic(grid, start, end, items)


def fixed_order(grid, start: int, end: int, items: list[Item]) -> list[tuple[str, int]]:
    """Visit the items in the given order; pick each cell optimally for that order."""
    if not items:
        return []
    layers = []
    prev = [(start, 0)]
    for item in items:
        layer = []
        for cell in item.cells:
            best_cost, best_back = None, None
            for back, (pc, pcost) in enumerate(prev):
                cost = pcost + grid.field(pc)[cell]
                if best_cost is None or cost < best_cost:
                    best_cost, best_back = cost, back
            layer.append((cell, best_cost, best_back))
        layers.append(layer)
        prev = [(cell, cost) for cell, cost, _ in layer]
    back = min(range(len(prev)), key=lambda i: prev[i][1] + grid.field(prev[i][0])[end])
    stops = []
    for item, layer in zip(reversed(items), reversed(layers)):
        cell, _, back_prev = layer[back]
        stops.append((item.pid, cell))
        back = back_prev
    stops.reverse()
    return stops


def _exact(grid, start: int, end: int, items: list[Item]) -> list[tuple[str, int]]:
    n = len(items)
    from_start = grid.field(start)
    cost: dict = {}  # (mask, item index, cell) -> (walked so far, previous key)
    by_mask: list[list] = [[] for _ in range(1 << n)]
    for j, item in enumerate(items):
        for cell in item.cells:
            key = (1 << j, j, cell)
            cost[key] = (from_start[cell], None)
            by_mask[1 << j].append(key)
    for mask in range(1, 1 << n):
        for key in by_mask[mask]:
            total = cost[key][0]
            row = grid.field(key[2])
            for k, item in enumerate(items):
                if mask >> k & 1:
                    continue
                nmask = mask | (1 << k)
                for nxt in item.cells:
                    new = total + row[nxt]
                    nkey = (nmask, k, nxt)
                    old = cost.get(nkey)
                    if old is None:
                        cost[nkey] = (new, key)
                        by_mask[nmask].append(nkey)
                    elif new < old[0]:
                        cost[nkey] = (new, key)
    full = (1 << n) - 1
    best = min(by_mask[full], key=lambda k: cost[k][0] + grid.field(k[2])[end])
    stops = []
    key = best
    while key is not None:
        stops.append((items[key[1]].pid, key[2]))
        key = cost[key][1]
    stops.reverse()
    return stops


def _heuristic(grid, start: int, end: int, items: list[Item]) -> list[tuple[str, int]]:
    seq = [(start, None)]
    left = list(range(len(items)))
    cur = start
    while left:
        row = grid.field(cur)
        _, j, cell = min((row[c], j, c) for j in left for c in items[j].cells)
        left.remove(j)
        seq.append((cell, j))
        cur = cell
    seq.append((end, None))
    improved = True
    while improved:
        improved = False
        for i in range(1, len(seq) - 2):
            before = grid.field(seq[i - 1][0])
            for j in range(i + 1, len(seq) - 1):
                a = seq[i][0]
                b = seq[j][0]
                after = seq[j + 1][0]
                delta = before[b] + grid.field(a)[after] - before[a] - grid.field(b)[after]
                if delta < 0:
                    seq[i:j + 1] = seq[i:j + 1][::-1]
                    improved = True
    order = [items[j] for _, j in seq[1:-1]]
    return fixed_order(grid, start, end, order)
