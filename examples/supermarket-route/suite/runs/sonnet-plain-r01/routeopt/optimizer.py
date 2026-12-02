"""Route optimization: shortest paths on the store grid + open-path TSP."""
from __future__ import annotations

import random
import time
from dataclasses import dataclass


# ---------------------------------------------------------------- TSP -------
def _held_karp(D, n, S, E):
    INF = float("inf")
    dp = [[INF] * n for _ in range(1 << n)]
    par = [[-1] * n for _ in range(1 << n)]
    for j in range(n):
        dp[1 << j][j] = D[S][j]
    for m in range(1, 1 << n):
        row = dp[m]
        for j in range(n):
            c = row[j]
            if c == INF:
                continue
            for k in range(n):
                if m >> k & 1:
                    continue
                nm = m | 1 << k
                v = c + D[j][k]
                if v < dp[nm][k]:
                    dp[nm][k], par[nm][k] = v, j
    full = (1 << n) - 1
    j = min(range(n), key=lambda j: dp[full][j] + D[j][E])
    order, m = [], full
    while j >= 0:
        order.append(j)
        m, j = m ^ (1 << j), par[m][j]
    return order[::-1]


def _cost(t, D):
    return sum(D[t[i]][t[i + 1]] for i in range(len(t) - 1))


def _two_opt(t, D, n):
    improved = False
    for i in range(1, n):
        for j in range(i + 1, n + 1):
            a, b, c, d = t[i - 1], t[i], t[j], t[j + 1]
            if D[a][c] + D[b][d] < D[a][b] + D[c][d]:
                t[i:j + 1] = t[i:j + 1][::-1]
                improved = True
    return improved


def _or_opt(t, D, n):
    improved = False
    for L in (1, 2, 3):
        i = 1
        while i + L - 1 <= n:
            seg = t[i:i + L]
            a, b = t[i - 1], t[i + L]
            gain = D[a][seg[0]] + D[seg[-1]][b] - D[a][b]
            if gain > 0:
                rest = t[:i] + t[i + L:]
                best, bp, brev = 0, -1, False
                for p in range(len(rest) - 1):
                    u, v = rest[p], rest[p + 1]
                    base = D[u][v]
                    g1 = gain - (D[u][seg[0]] + D[seg[-1]][v] - base)
                    g2 = gain - (D[u][seg[-1]] + D[seg[0]][v] - base)
                    if g1 > best:
                        best, bp, brev = g1, p, False
                    if g2 > best:
                        best, bp, brev = g2, p, True
                if bp >= 0:
                    t[:] = rest[:bp + 1] + (seg[::-1] if brev else seg) + rest[bp + 1:]
                    improved = True
            i += 1
    return improved


def _local_search(t, D, n):
    while _two_opt(t, D, n) | _or_opt(t, D, n):
        pass


def solve_open_tsp(D, n, S, E, iters=200, time_limit=5.0, seed=0):
    """Shortest path S -> (all of 0..n-1) -> E under distance matrix D.
    Exact (Held-Karp) for n <= 12, else nearest-neighbour + 2-opt/Or-opt
    local search + iterated local search with local double-bridge kicks."""
    if n <= 1:
        return list(range(n))
    if n <= 12:
        return _held_karp(D, n, S, E)
    rng = random.Random(seed)
    todo, cur, order = set(range(n)), S, []
    while todo:
        cur = min(todo, key=lambda j: D[cur][j])
        todo.discard(cur)
        order.append(cur)
    best = [S] + order + [E]
    _local_search(best, D, n)
    bc = _cost(best, D)
    deadline = time.monotonic() + time_limit
    win = min(n, 60)
    for _ in range(iters):
        if time.monotonic() > deadline:
            break
        lo = rng.randint(1, n - win + 1)
        p1, p2, p3 = sorted(rng.sample(range(lo, lo + win), 3))
        cand = best[:p1] + best[p2:p3] + best[p1:p2] + best[p3:]
        _local_search(cand, D, n)
        c = _cost(cand, D)
        if c < bc:
            best, bc = cand, c
    return best[1:n + 1]


# ----------------------------------------------------------- planning -------
def distance_matrix(store, nodes):
    """nodes: list of candidate-cell lists. D[i][j] = min walking distance."""
    n = len(nodes)
    D = [[0] * n for _ in range(n)]
    for i, cands in enumerate(nodes):
        dist, _ = store.bfs(cands)
        for j in range(n):
            if j != i:
                D[i][j] = min(dist[c] for c in nodes[j])
    return D


def plan_order(store, pids, iters=200, time_limit=5.0, seed=0):
    """Best visiting order of product ids (start = entrance, end = checkout)."""
    n = len(pids)
    nodes = [store.access_cells(p) for p in pids] + [[store.start], [store.end]]
    D = distance_matrix(store, nodes)
    order = solve_open_tsp(D, n, n, n + 1, iters, time_limit, seed)
    return [pids[i] for i in order]


@dataclass
class Route:
    order: list      # product ids in visiting order
    path: list       # flat cell indices, every step of the walk
    picks: list      # (index into path, product id)

    @property
    def steps(self):
        return len(self.path) - 1


def build_route(store, pids) -> Route:
    """Walk entrance -> pids in the given order -> checkout along shortest
    paths. Where a product is reachable from several aisle cells, a layered DP
    picks the cell that minimises the total walk."""
    layers = [[store.start]] + [store.access_cells(p) for p in pids] + [[store.end]]
    cost, backs, legs = {store.start: 0}, [], []
    for k in range(len(layers) - 1):
        nxt = layers[k + 1]
        newcost, prev, paths = {}, {}, {}
        for a in layers[k]:
            dist, par = store.bfs([a], targets=nxt, parents=True)
            for b in nxt:
                c = cost[a] + dist[b]
                paths[(a, b)] = store.path_from(par, b)
                if b not in newcost or c < newcost[b]:
                    newcost[b], prev[b] = c, a
        cost = newcost
        backs.append(prev)
        legs.append(paths)
    chosen, b = [], store.end
    for k in range(len(layers) - 2, -1, -1):
        a = backs[k][b]
        chosen.append(legs[k][(a, b)])
        b = a
    chosen.reverse()
    path, picks = [store.start], []
    for k, leg in enumerate(chosen):
        path.extend(leg[1:])
        if k < len(pids):
            picks.append((len(path) - 1, pids[k]))
    return Route(list(pids), path, picks)
