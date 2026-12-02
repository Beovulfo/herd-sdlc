"""Shortest walks on the grid and the visiting order of the requested products.

Point indexes: 0 = start, 1..n = requested products in list order, n+1 = exit.
Distances are 4-neighbour steps (unit cost). The optimizer minimises the total
walk from start through every product to the exit.
"""
from .model import RouteError, WALKABLE

EXACT_LIMIT = 12
INF = float("inf")


def bfs(store, source):
    """Return (dist, parent) lists over all cells from the flat index source. Cached per store."""
    cached = store.bfs_cache.get(source)
    if cached is not None:
        return cached
    width, height, walk = store.width, store.height, store.walk
    total = width * height
    dist = [-1] * total
    parent = [-1] * total
    dist[source] = 0
    queue = [source]
    head = 0
    while head < len(queue):
        cur = queue[head]
        head += 1
        r, c = divmod(cur, width)
        nd = dist[cur] + 1
        nbrs = []
        if r > 0:
            nbrs.append(cur - width)
        if r < height - 1:
            nbrs.append(cur + width)
        if c > 0:
            nbrs.append(cur - 1)
        if c < width - 1:
            nbrs.append(cur + 1)
        for nxt in nbrs:
            if walk[nxt] and dist[nxt] < 0:
                dist[nxt] = nd
                parent[nxt] = cur
                queue.append(nxt)
    result = (dist, parent)
    store.bfs_cache[source] = result
    return result


def pick_cell(store, product, dist_start):
    """Flat index of the cell the product is picked from, or None if unreachable.

    A floor product is picked by standing on it. A shelf product ('#') is picked
    from the first reachable adjacent walkable cell in the order up, down, left, right.
    """
    rows = store.rows
    r, c = product.row, product.col
    if rows[r][c] in WALKABLE:
        candidates = [(r, c)]
    else:
        candidates = [(r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)]
    for rr, cc in candidates:
        if 0 <= rr < store.height and 0 <= cc < store.width and rows[rr][cc] in WALKABLE:
            idx = store.index(rr, cc)
            if dist_start[idx] >= 0:
                return idx
    return None


class Problem:
    """One customer list on one store: the points to visit and the walk between them."""

    def __init__(self, store, ids):
        self.store = store
        self.ids = list(ids)
        self.n = len(self.ids)
        start = store.index(*store.start)
        exit_ = store.index(*store.exit)
        dist_start, _ = bfs(store, start)
        if dist_start[exit_] < 0:
            raise RouteError("the exit cannot be reached from the start")
        picks = []
        for pid in self.ids:
            product = store.products[pid]
            cell = pick_cell(store, product, dist_start)
            if cell is None:
                raise RouteError(
                    f"product {pid} ({product.name}) cannot be reached from the start")
            picks.append(cell)
        self.points = [start] + picks + [exit_]

    def cell_rc(self, point):
        return divmod(self.points[point], self.store.width)

    def path(self, a, b):
        """Flat cells walked from point a to point b, excluding a and including b."""
        src = self.points[a]
        dst = self.points[b]
        if src == dst:
            return []
        _, parent = bfs(self.store, src)
        cells = []
        cur = dst
        while cur != src:
            cells.append(cur)
            cur = parent[cur]
        cells.reverse()
        return cells


def distance_matrix(problem):
    m = len(problem.points)
    matrix = [[0] * m for _ in range(m)]
    for a in range(m):
        dist, _ = bfs(problem.store, problem.points[a])
        for b in range(m):
            matrix[a][b] = dist[problem.points[b]]
    return matrix


def route_length(matrix, seq):
    return sum(matrix[seq[i]][seq[i + 1]] for i in range(len(seq) - 1))


def held_karp(matrix, n):
    """Exact optimal order of nodes 1..n from start 0 to exit n+1."""
    full = 1 << n
    dp = [[INF] * n for _ in range(full)]
    parent = [[-1] * n for _ in range(full)]
    for j in range(n):
        dp[1 << j][j] = matrix[0][j + 1]
    for mask in range(1, full):
        row = dp[mask]
        for j in range(n):
            cost = row[j]
            if cost == INF:
                continue
            for k in range(n):
                bit = 1 << k
                if mask & bit:
                    continue
                nmask = mask | bit
                candidate = cost + matrix[j + 1][k + 1]
                if candidate < dp[nmask][k]:
                    dp[nmask][k] = candidate
                    parent[nmask][k] = j
    last = min(range(n), key=lambda j: dp[full - 1][j] + matrix[j + 1][n + 1])
    order = []
    mask = full - 1
    j = last
    while j != -1:
        order.append(j + 1)
        prev = parent[mask][j]
        mask ^= 1 << j
        j = prev
    order.reverse()
    return order


def heuristic(matrix, n):
    """Nearest neighbour from the start, then 2-opt with start and exit fixed."""
    remaining = set(range(1, n + 1))
    seq = [0]
    while remaining:
        cur = seq[-1]
        nxt = min(remaining, key=lambda k: (matrix[cur][k], k))
        seq.append(nxt)
        remaining.remove(nxt)
    seq.append(n + 1)
    improved = True
    while improved:
        improved = False
        for i in range(1, n):
            for j in range(i + 1, n + 1):
                a, b = seq[i - 1], seq[i]
                c, d = seq[j], seq[j + 1]
                if matrix[a][c] + matrix[b][d] < matrix[a][b] + matrix[c][d]:
                    seq[i:j + 1] = reversed(seq[i:j + 1])
                    improved = True
    return seq[1:-1]


def best_order(problem):
    """Return the optimized visiting order as point indexes 1..n.

    Exact up to EXACT_LIMIT products; heuristic above. Never worse than list order.
    """
    n = problem.n
    matrix = distance_matrix(problem)
    if n <= EXACT_LIMIT:
        order = held_karp(matrix, n)
    else:
        order = heuristic(matrix, n)
    listed = list(range(1, n + 1))
    if route_length(matrix, [0] + listed + [n + 1]) < route_length(matrix, [0] + order + [n + 1]):
        order = listed
    return order
