"""Distances on the store grid, the list-order route and the optimized route.

Time model: one move to a 4-connected floor cell costs 1 s and 1 distance;
one pick costs 1 s and 0 distance; the route ends back at the start cell S.
"""
from collections import Counter, deque
from dataclasses import dataclass, field

from .store import RouteError

HELD_KARP_MAX = 12  # exact search up to this many stops, heuristic above
STEPS = ((-1, 0), (1, 0), (0, -1), (0, 1))


@dataclass
class Stop:
    cell: int  # flat index (row * width + col) where the basket picker stands
    items: list = field(default_factory=list)  # [(product id, units)] in list order


@dataclass
class Route:
    name: str
    order: list  # stop indices in visiting order
    steps: list  # (kind, flat cell, product id); kind is "move" or "pick"
    distance: int
    time: int


@dataclass
class Plan:
    width: int
    list_route: Route
    opt_route: Route
    warnings: list


def plan(store, entries):
    rows = store.rows
    height, width = len(rows), len(rows[0])
    is_open = [ch in ".S" for row in rows for ch in row]

    def bfs(src):
        dist = [-1] * (height * width)
        dist[src] = 0
        queue = deque([src])
        while queue:
            cur = queue.popleft()
            r, c = divmod(cur, width)
            for dr, dc in STEPS:
                nr, nc = r + dr, c + dc
                if 0 <= nr < height and 0 <= nc < width:
                    n = nr * width + nc
                    if dist[n] < 0 and is_open[n]:
                        dist[n] = dist[cur] + 1
                        queue.append(n)
        return dist

    start = store.start[0] * width + store.start[1]
    dist_start = bfs(start)

    def pick_cell(product):
        """Flat cell to stand on for this product, or None when it cannot be reached."""
        r, c = product.cell
        if is_open[r * width + c]:
            access = [r * width + c]
        else:  # shelf: picked from an adjacent open cell
            access = []
            for dr, dc in STEPS:
                nr, nc = r + dr, c + dc
                if 0 <= nr < height and 0 <= nc < width and is_open[nr * width + nc]:
                    access.append(nr * width + nc)
        reach = [a for a in access if dist_start[a] >= 0]
        return min(reach, key=lambda a: (dist_start[a], a)) if reach else None

    units = Counter(entries)
    stops, by_cell = [], {}
    for pid, count in units.items():
        product = store.products[pid]
        cell = pick_cell(product)
        if cell is None:
            raise RouteError(f"requested product {pid} ({product.name}) cannot be reached from S")
        stop = by_cell.get(cell)
        if stop is None:
            stop = by_cell[cell] = Stop(cell)
            stops.append(stop)
        stop.items.append((pid, count))

    warnings = []
    for pid, product in store.products.items():
        if pid not in units and pick_cell(product) is None:
            warnings.append(
                f"product {pid} ({product.name}) cannot be reached and is not requested: skipped"
            )

    k = len(stops)
    cells = [s.cell for s in stops] + [start]  # node k is S
    dist = [bfs(c) for c in cells]
    cost = [[dist[a][cells[b]] for b in range(k + 1)] for a in range(k + 1)]

    list_seq = list(range(k))
    best_seq = _best_tour(k, cost)
    if _tour_cost(best_seq, cost, k) > _tour_cost(list_seq, cost, k):
        best_seq = list_seq  # never worse than list order

    list_route = _route("list-order", list_seq, stops, dist, start, width, is_open)
    opt_route = _route("optimized", best_seq, stops, dist, start, width, is_open)
    return Plan(width, list_route, opt_route, warnings)


def _tour_cost(seq, cost, hub):
    total = cost[hub][seq[0]] + cost[seq[-1]][hub]
    for a, b in zip(seq, seq[1:]):
        total += cost[a][b]
    return total


def _best_tour(k, cost):
    if k <= HELD_KARP_MAX:
        return _held_karp(k, cost)
    return _two_opt(_nearest(k, cost), cost, k)


def _held_karp(k, cost):
    inf = float("inf")
    full = 1 << k
    best = [[inf] * k for _ in range(full)]
    prev = [[-1] * k for _ in range(full)]
    for j in range(k):
        best[1 << j][j] = cost[k][j]
    for mask in range(1, full):
        row = best[mask]
        for j in range(k):
            cur = row[j]
            if cur == inf:
                continue
            for nxt in range(k):
                bit = 1 << nxt
                if mask & bit:
                    continue
                nmask = mask | bit
                value = cur + cost[j][nxt]
                if value < best[nmask][nxt]:
                    best[nmask][nxt] = value
                    prev[nmask][nxt] = j
    last = full - 1
    end = min(range(k), key=lambda j: best[last][j] + cost[j][k])
    seq = []
    mask, j = last, end
    while j != -1:
        seq.append(j)
        previous = prev[mask][j]
        mask ^= 1 << j
        j = previous
    seq.reverse()
    return seq


def _nearest(k, cost):
    left = set(range(k))
    cur = k
    seq = []
    while left:
        nxt = min(left, key=lambda j: (cost[cur][j], j))
        seq.append(nxt)
        left.remove(nxt)
        cur = nxt
    return seq


def _two_opt(seq, cost, hub):
    cyc = [hub] + seq
    n = len(cyc)
    improved = True
    while improved:
        improved = False
        for i in range(1, n - 1):
            for j in range(i + 1, n):
                a, b = cyc[i - 1], cyc[i]
                c, d = cyc[j], cyc[(j + 1) % n]
                if cost[a][c] + cost[b][d] < cost[a][b] + cost[c][d]:
                    cyc[i:j + 1] = cyc[i:j + 1][::-1]
                    improved = True
    return cyc[1:]


def _walk(cur, target, dt, width, is_open):
    """Cells to step onto, from cur (not included) to target, along shortest steps."""
    height = len(is_open) // width
    out = []
    while cur != target:
        r, c = divmod(cur, width)
        for dr, dc in STEPS:
            nr, nc = r + dr, c + dc
            if 0 <= nr < height and 0 <= nc < width:
                n = nr * width + nc
                if is_open[n] and dt[n] == dt[cur] - 1:
                    cur = n
                    out.append(n)
                    break
        else:
            raise RouteError("internal error: no step towards the next stop")
    return out


def _route(name, seq, stops, dist, start, width, is_open):
    steps = []
    cur = start
    for idx in list(seq) + [None]:
        if idx is None:
            target, dt = start, dist[len(stops)]
        else:
            target, dt = stops[idx].cell, dist[idx]
        for cell in _walk(cur, target, dt, width, is_open):
            steps.append(("move", cell, None))
        cur = target
        if idx is not None:
            for pid, count in stops[idx].items:
                for _ in range(count):
                    steps.append(("pick", target, pid))
    distance = sum(1 for kind, _, _ in steps if kind == "move")
    return Route(name, list(seq), steps, distance, len(steps))
