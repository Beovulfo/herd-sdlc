"""Route planning: grid distances between stops and the route optimizer.

The route is an open path ``entrance -> items (any order) -> checkout``.
Distances are walking distances on the store grid (BFS), so the planner works
for any layout: aisles, islands, dead ends, several entrances, and so on.

Solver:
* baskets with up to ``EXACT_LIMIT`` items are solved exactly (Held-Karp DP);
* larger baskets use nearest-neighbour construction followed by 2-opt and
  Or-opt local search (segments of 1-3 items, both orientations).

The optimizer never returns a route longer than the customer's list order.
"""

from __future__ import annotations

import math
from collections import deque

from .store import Product, Store

INF = math.inf
EXACT_LIMIT = 10


def bfs_distances(store: Store, sources) -> list[int]:
    """Shortest walking distance (in cells) from any source to every cell; -1 if unreachable."""
    w, size, walk = store.width, store.size, store.walkable
    dist = [-1] * size
    queue: deque[int] = deque()
    for s in sources:
        if dist[s] < 0:
            dist[s] = 0
            queue.append(s)
    while queue:
        i = queue.popleft()
        d = dist[i] + 1
        x = i % w
        candidates = []
        if x > 0:
            candidates.append(i - 1)
        if x < w - 1:
            candidates.append(i + 1)
        if i >= w:
            candidates.append(i - w)
        if i + w < size:
            candidates.append(i + w)
        for j in candidates:
            if walk[j] and dist[j] < 0:
                dist[j] = d
                queue.append(j)
    return dist


class Planner:
    """Plans the route for one basket.

    Each item can be picked from one of its access cells. The planner works in
    two steps:

    1. ``optimal_order``: find the visiting order with the TSP solver, using the
       best-case distance between items (min over access cells).
    2. ``assign``: for a fixed order, choose exactly one pick cell per item
       (Viterbi over access cells), so the planned distance is exactly what the
       simulator walks.

    Walking distances are cached per source cell, so each distinct access cell
    costs one BFS.
    """

    def __init__(self, store: Store, items: list[Product]):
        self.store = store
        self.items = list(items)
        self.access = [store.access_cells(p.id) for p in items]
        self._dist: dict[int, list[int]] = {}
        from_entrance = self.dist_from(store.entrance)
        if from_entrance[store.checkout] < 0:
            raise ValueError("the checkout cannot be reached from the entrance")
        for p, cells in zip(self.items, self.access):
            if not any(from_entrance[c] >= 0 for c in cells):
                raise ValueError(f"product {p.id} cannot be reached from the entrance")

    def dist_from(self, cell: int) -> list[int]:
        if cell not in self._dist:
            self._dist[cell] = bfs_distances(self.store, [cell])
        return self._dist[cell]

    def matrix(self) -> list[list[float]]:
        """Node distance matrix: 0 = entrance, 1..n = items, n+1 = checkout."""
        layers = [[self.store.entrance], *self.access, [self.store.checkout]]
        size = len(layers)
        matrix = [[INF] * size for _ in range(size)]
        for i, src_cells in enumerate(layers):
            for src in src_cells:
                dist = self.dist_from(src)
                for j, dst_cells in enumerate(layers):
                    for dst in dst_cells:
                        if dist[dst] >= 0 and dist[dst] < matrix[i][j]:
                            matrix[i][j] = dist[dst]
        return matrix

    def optimal_order(self) -> list[int]:
        """Best visiting order as 0-based indices into ``self.items``."""
        return [k - 1 for k in optimize(self.matrix())]

    def assign(self, order: list[int]) -> tuple[list[int], float]:
        """Choose one pick cell per item for this order.

        Returns (pick cells in visiting order, total walking distance in cells).
        """
        layers = [[self.store.entrance], *[self.access[k] for k in order], [self.store.checkout]]
        cost: dict[int, float] = {self.store.entrance: 0}
        backs: list[dict[int, int]] = []
        for layer in layers[1:]:
            new_cost: dict[int, float] = {}
            back: dict[int, int] = {}
            for c in layer:
                best, arg = INF, -1
                for p, cp in cost.items():
                    d = self.dist_from(p)[c]
                    if d >= 0 and cp + d < best:
                        best, arg = cp + d, p
                if arg >= 0:
                    new_cost[c] = best
                    back[c] = arg
            if not new_cost:
                raise ValueError("no walkable route through this visiting order")
            cost = new_cost
            backs.append(back)
        total = cost[self.store.checkout]
        chain = [self.store.checkout]
        for back in reversed(backs):
            chain.append(back[chain[-1]])
        chain.reverse()  # entrance, pick cells..., checkout
        return chain[1:-1], total


def path_cost(matrix, path: list[int]) -> float:
    return sum(matrix[a][b] for a, b in zip(path, path[1:]))


def _held_karp(matrix, n: int) -> list[int]:
    """Exact open-path TSP with fixed endpoints 0 and n+1. Items are nodes 1..n."""
    end = n + 1
    full = (1 << n) - 1
    dp = [[INF] * n for _ in range(1 << n)]
    parent = [[-1] * n for _ in range(1 << n)]
    for j in range(n):
        dp[1 << j][j] = matrix[0][j + 1]
    for mask in range(1, 1 << n):
        for j in range(n):
            cur = dp[mask][j]
            if cur == INF:
                continue
            for k in range(n):
                if mask >> k & 1:
                    continue
                nm = mask | (1 << k)
                cand = cur + matrix[j + 1][k + 1]
                if cand < dp[nm][k]:
                    dp[nm][k] = cand
                    parent[nm][k] = j
    last = min(range(n), key=lambda j: dp[full][j] + matrix[j + 1][end])
    order: list[int] = []
    mask, j = full, last
    while j != -1:
        order.append(j + 1)
        prev = parent[mask][j]
        mask ^= 1 << j
        j = prev
    order.reverse()
    return order


def _two_opt(matrix, p: list[int]) -> bool:
    """Apply the first improving 2-opt reversal in place. Endpoints stay fixed."""
    m = len(p) - 1
    for i in range(1, m - 1):
        for j in range(i + 1, m):
            a, b, c, d = p[i - 1], p[i], p[j], p[j + 1]
            if matrix[a][c] + matrix[b][d] < matrix[a][b] + matrix[c][d] - 1e-9:
                p[i : j + 1] = reversed(p[i : j + 1])
                return True
    return False


def _or_opt(matrix, p: list[int]) -> bool:
    """Move a segment of 1-3 items elsewhere (optionally reversed). Endpoints stay fixed."""
    m = len(p) - 1
    for seg_len in (1, 2, 3):
        for i in range(1, m - seg_len + 1):
            k = i + seg_len - 1
            a, s0, s1, b = p[i - 1], p[i], p[k], p[k + 1]
            removal_gain = matrix[a][s0] + matrix[s1][b] - matrix[a][b]
            for t in range(m):
                if i - 1 <= t <= k:
                    continue
                u, v = p[t], p[t + 1]
                base = matrix[u][v]
                forward = matrix[u][s0] + matrix[s1][v] - base
                reverse = matrix[u][s1] + matrix[s0][v] - base
                best = min(forward, reverse)
                if best < removal_gain - 1e-9:
                    seg = p[i : k + 1]
                    if reverse < forward:
                        seg.reverse()
                    rest = p[:i] + p[k + 1 :]
                    pos = rest.index(u)
                    p[:] = rest[: pos + 1] + seg + rest[pos + 1 :]
                    return True
    return False


def _heuristic(matrix, n: int, start: list[int] | None = None) -> list[int]:
    end = n + 1
    if start is None:
        remaining = set(range(1, n + 1))
        path = [0]
        while remaining:
            nxt = min(remaining, key=lambda k: matrix[path[-1]][k])
            path.append(nxt)
            remaining.remove(nxt)
    else:
        path = [0] + list(start)
    path.append(end)
    improved = True
    while improved:
        improved = _two_opt(matrix, path) or _or_opt(matrix, path)
    return path[1:-1]


def optimize(matrix) -> list[int]:
    """Return the best visiting order as node indices 1..n (n = len(matrix) - 2)."""
    n = len(matrix) - 2
    identity = list(range(1, n + 1))
    if n <= 1:
        return identity
    candidate = _held_karp(matrix, n) if n <= EXACT_LIMIT else _heuristic(matrix, n)
    full_cost = lambda order: path_cost(matrix, [0] + order + [n + 1])  # noqa: E731
    return candidate if full_cost(candidate) <= full_cost(identity) else identity


def optimize_basket(store: Store, items: list[Product]) -> list[Product]:
    planner = Planner(store, items)
    return [items[k] for k in planner.optimal_order()]
