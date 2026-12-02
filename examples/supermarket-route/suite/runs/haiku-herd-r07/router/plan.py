"""Pick order and access cells for the delivery route.

Every requested product is picked from one of its access cells (a walkable
cell next to its shelf). The route starts and ends at the station.

- Up to EXACT_LIMIT products: exact search (Held-Karp over subsets, with the
  access cell chosen inside the search).
- Above that: nearest neighbour + 2-opt on the product order, then the access
  cells are chosen exactly for that order. The customer's list order is always
  a candidate too, so the optimized route is never longer than the baseline.

Baseline (list-order route): products in customer order, each picked from the
access cell nearest to the current position (ties: lowest cell, i.e. row then col).

Time model (see simulate.py): 1 s per cell move, 5 s per pick.
"""
from . import grid

EXACT_LIMIT = 8


class Route:
    """A finished route: the picks in visiting order plus the station."""

    def __init__(self, name, store, picks):
        self.name = name
        self.store = store
        self.picks = picks  # list of (Product, access cell)

    def units(self):
        """Each unit is ('move', cell, None) or ('pick', cell, product id), in order."""
        adj = self.store.adj
        out = []
        cur = self.store.station
        for product, cell in self.picks:
            for step in grid.shortest_path(adj, cur, cell):
                out.append(("move", step, None))
            out.append(("pick", cell, product.id))
            cur = cell
        for step in grid.shortest_path(adj, cur, self.store.station):
            out.append(("move", step, None))
        return out


def _matrix(store, nodes):
    """Walking distance between every pair of nodes (symmetric, filled once per pair)."""
    nodes = list(dict.fromkeys(nodes))
    dist = {a: {a: 0} for a in nodes}
    for i, a in enumerate(nodes):
        later = nodes[i + 1:]
        if not later:
            break
        for b, d in grid.distances_from(store.adj, a, later).items():
            dist[a][b] = d
            dist[b][a] = d
    return dist


def _best_cells(dist, start, seq):
    """Exact access-cell choice for a fixed product order. seq: candidate lists in order."""
    cost = {c: dist[start][c] for c in seq[0]}
    backs = []
    for cands in seq[1:]:
        new, back = {}, {}
        for d in cands:
            prev = min(cost, key=lambda x: (cost[x] + dist[x][d], x))
            new[d] = cost[prev] + dist[prev][d]
            back[d] = prev
        backs.append(back)
        cost = new
    last = min(cost, key=lambda x: (cost[x] + dist[x][start], x))
    total = cost[last] + dist[last][start]
    cells = [last]
    for back in reversed(backs):
        cells.append(back[cells[-1]])
    cells.reverse()
    return total, cells


def _exact(dist, start, cands):
    """Held-Karp over (subset, last product, last access cell). Returns (total, [(i, cell)])."""
    n = len(cands)
    best = {}
    for j in range(n):
        for c in cands[j]:
            best[(1 << j, j, c)] = (dist[start][c], None)
    for mask in range(1, 1 << n):
        for j in range(n):
            if not (mask >> j) & 1:
                continue
            for c in cands[j]:
                key = (mask, j, c)
                if key not in best:
                    continue
                base = best[key][0]
                for k in range(n):
                    if (mask >> k) & 1:
                        continue
                    nmask = mask | (1 << k)
                    for d in cands[k]:
                        nkey = (nmask, k, d)
                        val = base + dist[c][d]
                        if nkey not in best or val < best[nkey][0]:
                            best[nkey] = (val, key)
    full = (1 << n) - 1
    total, key = min(
        (best[k][0] + dist[k[2]][start], k) for k in best if k[0] == full
    )
    order = []
    while key is not None:
        order.append((key[1], key[2]))
        key = best[key][1]
    order.reverse()
    return total, order


def _heuristic_order(dist, start, cands):
    """Nearest neighbour, then 2-opt on the product order with cells fixed by the NN pass."""
    n = len(cands)
    cur = start
    left = set(range(n))
    seq, fixed = [], {}
    while left:
        _, cell, i = min((dist[cur][c], c, i) for i in left for c in cands[i])
        seq.append(i)
        fixed[i] = cell
        left.discard(i)
        cur = cell

    def length(order):
        pts = [start] + [fixed[i] for i in order] + [start]
        return sum(dist[pts[k]][pts[k + 1]] for k in range(len(pts) - 1))

    best_len = length(seq)
    improved = True
    while improved:
        improved = False
        for i in range(n - 1):
            for j in range(i + 1, n):
                cand = seq[:i] + seq[i:j + 1][::-1] + seq[j + 1:]
                cand_len = length(cand)
                if cand_len < best_len:
                    seq, best_len = cand, cand_len
                    improved = True
    return seq


def _list_order_baseline(dist, start, cands):
    """Products in list order, each from the access cell nearest the current position."""
    cur = start
    picks, total = [], 0
    for i, cl in enumerate(cands):
        cell = min(cl, key=lambda x: (dist[cur][x], x))
        total += dist[cur][cell]
        picks.append((i, cell))
        cur = cell
    total += dist[cur][start]
    return total, picks


def plan_routes(store):
    """Return (optimized Route, baseline Route) for store.requested."""
    products = [store.products[pid] for pid in store.requested]
    if not products:
        return Route("optimized", store, []), Route("baseline", store, [])
    start = store.station
    cands = [p.access for p in products]
    nodes = [start] + [c for cl in cands for c in cl]
    dist = _matrix(store, nodes)

    _, base_picks = _list_order_baseline(dist, start, cands)
    base_order = [(i, cell) for i, cell in base_picks]
    baseline = Route("baseline", store, [(products[i], cell) for i, cell in base_order])

    # Candidate 1: the list order with its access cells chosen exactly.
    list_total, list_cells = _best_cells(dist, start, cands)
    best_total = list_total
    best_picks = list(zip(range(len(products)), list_cells))

    if len(products) <= EXACT_LIMIT:
        total, picks = _exact(dist, start, cands)
    else:
        seq = _heuristic_order(dist, start, cands)
        total_h, cells_h = _best_cells(dist, start, [cands[i] for i in seq])
        total, picks = total_h, list(zip(seq, cells_h))
    if total < best_total:
        best_total, best_picks = total, picks

    optimized = Route("optimized", store, [(products[i], cell) for i, cell in best_picks])
    return optimized, baseline
