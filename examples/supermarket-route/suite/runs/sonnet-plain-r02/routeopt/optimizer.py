"""Route optimisation: open-path TSP over products with pick-face selection.

Pipeline
1. Every product has one or more *access cells* (walkable cells adjacent to the
   shelf slot). BFS from each distinct access cell gives exact walking
   distances on the real map, so any layout works (aisles, islands, pillars,
   dead ends...).
2. Product-to-product distance = cheapest access-cell pair. Order is found with
   exact Held-Karp DP (<= 12 items) or nearest-neighbour + 2-opt + Or-opt +
   iterated local search for larger lists.
3. A Viterbi pass picks the best access cell per product for the chosen order
   (e.g. which side of a shelf/aisle end to stand on).
4. Legs are expanded to cell-by-cell shortest paths.

The same `realize` step is used for the un-optimised list-order baseline, so
the only difference between the two routes is the visiting order.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass

INF = 10 ** 9


class Problem:
    """Distance data for a store + item list. Nodes: items 0..n-1, start=n, end=n+1."""

    def __init__(self, store, grid, item_ids):
        self.store, self.grid, self.ids = store, grid, list(item_ids)
        n = self.n = len(self.ids)
        self.access = []  # per node: list of k-indices
        self.cells = []   # k-index -> grid cell
        kidx = {}

        def k_of(cell):
            if cell not in kidx:
                kidx[cell] = len(self.cells)
                self.cells.append(cell)
            return kidx[cell]

        for pid in self.ids:
            cs = []
            for (x, y) in store.products[pid].locations:
                cs.extend(grid.access_cells(x, y))
            if not cs:
                raise ValueError(f"product {pid} is not reachable from any walkable cell")
            self.access.append(sorted({k_of(c) for c in cs}))
        self.access.append([k_of(grid.idx(*store.start))])
        self.access.append([k_of(grid.idx(*store.end))])

        K = len(self.cells)
        self.M = []
        for k in range(K):
            dist = grid.bfs(self.cells[k], self.cells)
            self.M.append([dist[c] for c in self.cells])
        sk = self.access[n][0]
        for node, ks in enumerate(self.access):
            if all(self.M[sk][k] < 0 for k in ks):
                name = self.ids[node] if node < n else "packing station"
                raise ValueError(f"{name} cannot be reached from the store entrance")
        # node-level distance = best access-cell pair
        N = n + 2
        self.D = [[0] * N for _ in range(N)]
        for i in range(N):
            for j in range(i + 1, N):
                self.D[i][j] = self.D[j][i] = min(
                    self.M[a][b] for a in self.access[i] for b in self.access[j])

    @property
    def start(self):
        return self.n

    @property
    def end(self):
        return self.n + 1


# ---------------------------------------------------------------- ordering ---

def held_karp(D, n, s, e):
    full = (1 << n) - 1
    dp = [[INF] * n for _ in range(1 << n)]
    par = [[-1] * n for _ in range(1 << n)]
    for j in range(n):
        dp[1 << j][j] = D[s][j]
    for mask in range(1, 1 << n):
        row = dp[mask]
        for j in range(n):
            c = row[j]
            if c >= INF:
                continue
            for k in range(n):
                if mask >> k & 1:
                    continue
                m2 = mask | 1 << k
                v = c + D[j][k]
                if v < dp[m2][k]:
                    dp[m2][k] = v
                    par[m2][k] = j
    last = min(range(n), key=lambda j: dp[full][j] + D[j][e])
    order, mask = [], full
    while last != -1:
        order.append(last)
        prev = par[mask][last]
        mask ^= 1 << last
        last = prev
    return order[::-1]


def path_cost(D, p):
    return sum(D[p[i]][p[i + 1]] for i in range(len(p) - 1))


def local_search(D, p):
    """2-opt + Or-opt (segments of 1-3, either orientation) on interior of p."""
    n = len(p) - 2
    improved = True
    while improved:
        improved = False
        # 2-opt
        for i in range(1, n):
            for j in range(i + 1, n + 1):
                a, b, c, d = p[i - 1], p[i], p[j], p[j + 1]
                if D[a][c] + D[b][d] < D[a][b] + D[c][d]:
                    p[i:j + 1] = p[i:j + 1][::-1]
                    improved = True
        # Or-opt
        for L in (1, 2, 3):
            i = 1
            while i + L - 1 <= n:
                seg = p[i:i + L]
                a, b = p[i - 1], p[i + L]
                gain = D[a][seg[0]] + D[seg[-1]][b] - D[a][b]
                rest = p[:i] + p[i + L:]
                best, bpos, brev = 0, None, False
                for k in range(len(rest) - 1):
                    u, v = rest[k], rest[k + 1]
                    base = D[u][v]
                    f = D[u][seg[0]] + D[seg[-1]][v] - base
                    r = D[u][seg[-1]] + D[seg[0]][v] - base
                    for cost, rev in ((f, False), (r, True)):
                        if gain - cost > best:
                            best, bpos, brev = gain - cost, k, rev
                if bpos is not None:
                    ins = seg[::-1] if brev else seg
                    p[:] = rest[:bpos + 1] + ins + rest[bpos + 1:]
                    improved = True
                i += 1
    return p


def nearest_neighbour(D, n, s, rng, randomise=False):
    left, cur, order = set(range(n)), s, []
    while left:
        if randomise and len(left) > 2 and rng.random() < 0.25:
            nxt = rng.choice(list(left))
        else:
            nxt = min(left, key=lambda j: D[cur][j])
        order.append(nxt)
        left.discard(nxt)
        cur = nxt
    return order


def solve_order(prob, time_limit=2.0, seed=0, exact_max=12):
    n, D, s, e = prob.n, prob.D, prob.start, prob.end
    if n == 0:
        return []
    if n <= exact_max:
        return held_karp(D, n, s, e)
    rng = random.Random(seed)
    deadline = time.time() + time_limit
    best = local_search(D, [s] + nearest_neighbour(D, n, s, rng) + [e])
    best_c = path_cost(D, best)
    cur, cur_c = best[:], best_c
    stale, patience = 0, max(60, 6 * n)
    while time.time() < deadline and stale < patience:
        cand = cur[:]
        if rng.random() < 0.1:   # occasional fresh randomised restart
            cand = [s] + nearest_neighbour(D, n, s, rng, True) + [e]
        else:                    # double-bridge kick
            i, j, k = sorted(rng.sample(range(1, n + 1), 3))
            cand = cand[:i] + cand[j:k] + cand[i:j] + cand[k:]
        local_search(D, cand)
        c = path_cost(D, cand)
        if c <= cur_c:
            cur, cur_c = cand, c
        if c < best_c:
            best, best_c, stale = cand[:], c, 0
        else:
            stale += 1
    return best[1:-1]


# ------------------------------------------------------------- realisation ---

@dataclass
class Route:
    order: list          # product ids in visiting order
    stop_cells: list     # grid cell where each product is picked
    cells: list          # full cell path incl. start, every step, end
    pick_at: dict        # index in `cells` -> list of product ids picked there
    steps: int           # number of moves

    def distance_m(self, cell_size):
        return self.steps * cell_size


def realize(prob, order_idx):
    """Choose best access cell per stop (Viterbi) and expand to a cell path."""
    M, access = prob.M, prob.access
    layers = [access[prob.start]] + [access[i] for i in order_idx] + [access[prob.end]]
    cost = [{k: 0 for k in layers[0]}]
    back = [{}]
    for li in range(1, len(layers)):
        cur, bk = {}, {}
        for k in layers[li]:
            best, arg = INF, None
            for kp, cp in cost[-1].items():
                d = M[kp][k]
                if d >= 0 and cp + d < best:
                    best, arg = cp + d, kp
            cur[k], bk[k] = best, arg
        cost.append(cur)
        back.append(bk)
    k = min(cost[-1], key=cost[-1].get)
    chain = [k]
    for li in range(len(layers) - 1, 0, -1):
        k = back[li][k]
        chain.append(k)
    chain.reverse()
    stop_cells = [prob.cells[k] for k in chain]
    cells = [stop_cells[0]]
    pick_at = {}
    for i in range(1, len(stop_cells)):
        cells.extend(prob.grid.shortest_path(stop_cells[i - 1], stop_cells[i]))
        if i <= len(order_idx):
            pick_at.setdefault(len(cells) - 1, []).append(prob.ids[order_idx[i - 1]])
    return Route([prob.ids[i] for i in order_idx], stop_cells[1:-1], cells, pick_at,
                 len(cells) - 1)


def plan(store, grid, item_ids, time_limit=2.0, seed=0):
    """Return (optimised_route, list_order_route)."""
    prob = Problem(store, grid, item_ids)
    opt = realize(prob, solve_order(prob, time_limit, seed))
    base = realize(prob, list(range(prob.n)))
    return opt, base
