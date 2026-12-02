"""Route optimisation: shortest picking tour entrance -> all products -> checkout.

Pipeline
  1. Each product has 1-4 possible pick cells (walkable cells touching its shelf).
  2. Exact shortest-path distances (BFS on the real map, so walls/shelves are respected)
     between all pick cells.
  3. Order the products: exact DP over (product, pick cell) for <=8 items, Held-Karp for <=12, otherwise nearest-neighbour +
     2-opt + Or-opt wrapped in iterated local search (double-bridge kicks) under a time cap.
  3b. polish the order with relocate/reverse moves scored on the true cost.
  4. Given the order, pick the best access cell per product (and the best entrance /
     checkout) exactly with a layered DP (Viterbi).
The list-order baseline uses step 4 too, so it is *not* handicapped by bad pick sides:
all savings come from ordering alone.
"""
from __future__ import annotations
import random
import time
from dataclasses import dataclass, field

INF = 10 ** 9


@dataclass
class Plan:
    name: str
    start: int
    end: int
    stops: list            # [(Product, cell)] in visiting order
    distance_cells: int
    legs: list = field(default_factory=list)  # filled lazily by simulator


class _Dist:
    """Cell-to-cell shortest distances between a fixed set of cells."""
    def __init__(self, store, cells):
        cells = set(cells)
        self.rows = {}
        for c in cells:
            d = store.bfs(c, cells)
            self.rows[c] = {k: d[k] for k in cells}

    def __call__(self, a, b):
        v = self.rows[a][b]
        return v if v >= 0 else INF


def _prepare(store, items):
    prods = [store.products[pid] for pid, _ in items]
    cands = [store.access_cells(p.id) for p in prods]
    cells = set(store.starts) | set(store.ends)
    for c in cands:
        cells.update(c)
    return prods, cands, _Dist(store, cells)


def _assign(store, dist, cands, order):
    """Best (start, access cells, end) for a fixed product order. Returns (cost, start, cells, end)."""
    layers = [store.starts] + [cands[i] for i in order] + [store.ends]
    best = {c: 0 for c in layers[0]}
    back = []
    for layer in layers[1:]:
        nb, bp = {}, {}
        for c in layer:
            p = min(best, key=lambda q: best[q] + dist(q, c))
            nb[c], bp[c] = best[p] + dist(p, c), p
        best, back = nb, back + [bp]
    end = min(best, key=best.get)
    cost, chain, c = best[end], [end], end
    for bp in reversed(back):
        c = bp[c]
        chain.append(c)
    chain.reverse()
    return cost, chain[0], chain[1:-1], end


def _matrix(store, cands, dist):
    n = len(cands)
    D = [[0] * (n + 2) for _ in range(n + 2)]       # node n = start, n+1 = end
    for i in range(n):
        for j in range(i + 1, n):
            D[i][j] = D[j][i] = min(dist(a, b) for a in cands[i] for b in cands[j])
        D[n][i] = D[i][n] = min(dist(s, a) for s in store.starts for a in cands[i])
        D[i][n + 1] = D[n + 1][i] = min(dist(e, a) for e in store.ends for a in cands[i])
    D[n][n + 1] = D[n + 1][n] = min(dist(s, e) for s in store.starts for e in store.ends)
    return D


def _held_karp(D, n):
    S, E = n, n + 1
    full = 1 << n
    dp = [[INF] * n for _ in range(full)]
    par = [[-1] * n for _ in range(full)]
    for j in range(n):
        dp[1 << j][j] = D[S][j]
    for m in range(1, full):
        row = dp[m]
        for j in range(n):
            if not (m >> j) & 1 or row[j] >= INF:
                continue
            for k in range(n):
                if (m >> k) & 1:
                    continue
                nm, c = m | (1 << k), row[j] + D[j][k]
                if c < dp[nm][k]:
                    dp[nm][k], par[nm][k] = c, j
    m = full - 1
    j = min(range(n), key=lambda j: dp[m][j] + D[j][E])
    order = []
    while j >= 0:
        order.append(j)
        m, j = m & ~(1 << j), par[m][j]
        if j < 0:
            break
    order.reverse()
    return order


def _cost(D, p):
    return sum(D[p[i]][p[i + 1]] for i in range(len(p) - 1))


def _local_search(D, p):
    """2-opt + Or-opt on path p whose first/last nodes are fixed. Mutates and returns p."""
    n = len(p)
    improved = True
    while improved:
        improved = False
        for i in range(1, n - 2):                       # 2-opt
            a, b = p[i - 1], p[i]
            for j in range(i + 1, n - 1):
                c, d = p[j], p[j + 1]
                if D[a][c] + D[b][d] < D[a][b] + D[c][d]:
                    p[i:j + 1] = p[i:j + 1][::-1]
                    a, b = p[i - 1], p[i]
                    improved = True
        for seg in (1, 2, 3):                           # Or-opt (segment move, either direction)
            i = 1
            while i + seg <= n - 1:
                s = p[i:i + seg]
                a, b = p[i - 1], p[i + seg]
                gain = D[a][s[0]] + D[s[-1]][b] - D[a][b]
                rest = p[:i] + p[i + seg:]
                best, bk, brev = 0, None, False
                for k in range(len(rest) - 1):
                    x, y = rest[k], rest[k + 1]
                    base = D[x][y]
                    f = D[x][s[0]] + D[s[-1]][y] - base
                    r = D[x][s[-1]] + D[s[0]][y] - base
                    if gain - f > best:
                        best, bk, brev = gain - f, k, False
                    if gain - r > best:
                        best, bk, brev = gain - r, k, True
                if bk is not None:
                    ins = s[::-1] if brev else s
                    p[:] = rest[:bk + 1] + ins + rest[bk + 1:]
                    improved = True
                i += 1
    return p


def _nearest_neighbour(D, n):
    left, cur, out = set(range(n)), n, []
    while left:
        cur = min(left, key=lambda j: D[cur][j])
        left.remove(cur)
        out.append(cur)
    return out


def _heuristic(D, n, time_limit, seed):
    rng = random.Random(seed)
    p = _local_search(D, [n] + _nearest_neighbour(D, n) + [n + 1])
    best, bc = p[:], _cost(D, p)
    cur, cc = best[:], bc
    deadline = time.time() + time_limit
    stale = 0
    while time.time() < deadline and stale < 400 and n >= 8:
        q = cur[:]
        a, b, c = sorted(rng.sample(range(1, n + 1), 3))   # double bridge
        q = q[:a] + q[b:c] + q[a:b] + q[c:]
        _local_search(D, q)
        qc = _cost(D, q)
        if qc < cc:
            cur, cc = q, qc
        if qc < bc:
            best, bc, stale = q[:], qc, 0
        else:
            stale += 1
        if cc > bc * 1.02:     # drift back if wandering
            cur, cc = best[:], bc
    return best[1:-1]


def _exact_cells(store, dist, cands, n):
    """Exact optimum incl. choice of pick cell (DP over product-subset x pick cell)."""
    full = 1 << n
    dp = {}
    for j in range(n):
        for ci, c in enumerate(cands[j]):
            dp[(1 << j, j, ci)] = (min(dist(s, c) for s in store.starts), None)
    for m in range(1, full):
        for j in range(n):
            if not (m >> j) & 1:
                continue
            for ci, c in enumerate(cands[j]):
                cur = dp.get((m, j, ci))
                if cur is None:
                    continue
                for k in range(n):
                    if (m >> k) & 1:
                        continue
                    for ck, c2 in enumerate(cands[k]):
                        v, key = cur[0] + dist(c, c2), (m | (1 << k), k, ck)
                        if key not in dp or v < dp[key][0]:
                            dp[key] = (v, (m, j, ci))
    m = full - 1
    key = min(((m, j, ci) for j in range(n) for ci in range(len(cands[j]))),
              key=lambda k: dp[k][0] + min(dist(cands[k[1]][k[2]], e) for e in store.ends))
    order = []
    while key:
        order.append(key[1])
        key = dp[key][1]
    return order[::-1]


def _polish(store, dist, cands, order, deadline):
    """Local search on the TRUE cost (pick-cell choice included): relocate + reverse moves."""
    n = len(order)
    cost = lambda o: _assign(store, dist, cands, o)[0]
    cur, cc = order[:], cost(order)
    improved = True
    while improved and time.time() < deadline:
        improved = False
        for i in range(n):
            for j in range(n):
                if i == j or time.time() > deadline:
                    continue
                q = cur[:]
                q.insert(j, q.pop(i))
                qc = cost(q)
                if qc < cc:
                    cur, cc, improved = q, qc, True
        for i in range(n - 1):
            for j in range(i + 1, n):
                if time.time() > deadline:
                    break
                q = cur[:i] + cur[i:j + 1][::-1] + cur[j + 1:]
                qc = cost(q)
                if qc < cc:
                    cur, cc, improved = q, qc, True
    return cur


def _plan_for(store, name, prods, cands, dist, order):
    cost, s, cells, e = _assign(store, dist, cands, order)
    return Plan(name, s, e, [(prods[i], c) for i, c in zip(order, cells)], cost)


def optimize(store, items, time_limit=3.0, seed=0):
    """Best picking route for `items` [(id, name)]; returns Plan."""
    prods, cands, dist = _prepare(store, items)
    n = len(prods)
    if n == 0:
        return _plan_for(store, "optimized", prods, cands, dist, [])
    if n <= 8:
        order = _exact_cells(store, dist, cands, n)
    else:
        D = _matrix(store, cands, dist)
        t0 = time.time()
        order = _held_karp(D, n) if n <= 12 else _heuristic(D, n, time_limit * 0.6, seed)
        order = _polish(store, dist, cands, order, t0 + time_limit)
    return _plan_for(store, "optimized", prods, cands, dist, order)


def list_order_plan(store, items):
    """Baseline: visit products in the order of the customer's list (shortest walk between)."""
    prods, cands, dist = _prepare(store, items)
    return _plan_for(store, "list-order", prods, cands, dist, list(range(len(prods))))
