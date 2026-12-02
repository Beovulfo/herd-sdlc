"""Visiting order for the picker: exact (Held-Karp) for short lists, nearest neighbour + 2-opt otherwise."""

from .store import InputError

EXACT_LIMIT = 10  # lists up to this size are solved exactly


class Costs:
    """Walking distances in cells between start, the items' pick cells and the end (if any)."""

    def __init__(self, start, dist, end):
        self.start = start   # start[i]: cells from the start to item i
        self.dist = dist     # dist[i][j]: cells from item i to item j
        self.end = end       # end[i]: cells from item i to the end cell (0 when no end cell)
        self.size = len(start)

    def cost(self, order):
        """Total walking cells for visiting the items in this order (indexes)."""
        if not order:
            return 0
        total = self.start[order[0]]
        for a, b in zip(order, order[1:]):
            total += self.dist[a][b]
        return total + self.end[order[-1]]


def build_costs(store, ids):
    picks = [store.pick[pid] for pid in ids]
    targets = set(picks)
    if store.end is not None:
        targets.add(store.end)
    grid = store.grid
    from_start = grid.distances(store.start, targets)
    start = [from_start[c] for c in picks]
    if any(v < 0 for v in start):
        raise InputError("list: a requested product cannot be reached from the start")
    dist = []
    end = []
    for c in picks:
        row = grid.distances(c, targets)
        dist.append([row[d] for d in picks])
        end.append(row[store.end] if store.end is not None else 0)
    return Costs(start, dist, end)


def optimize_order(costs):
    """Return the item indexes in the visiting order with the fewest walking cells."""
    if costs.size <= EXACT_LIMIT:
        return held_karp(costs)
    return two_opt(costs, nearest_neighbour(costs))


def held_karp(c):
    k = c.size
    full = (1 << k) - 1
    inf = float("inf")
    dp = [[inf] * k for _ in range(1 << k)]
    parent = [[-1] * k for _ in range(1 << k)]
    for j in range(k):
        dp[1 << j][j] = c.start[j]
    for mask in range(1, 1 << k):
        row = dp[mask]
        for j in range(k):
            cur = row[j]
            if cur == inf:
                continue
            for nxt in range(k):
                bit = 1 << nxt
                if mask & bit:
                    continue
                nm = mask | bit
                value = cur + c.dist[j][nxt]
                if value < dp[nm][nxt]:
                    dp[nm][nxt] = value
                    parent[nm][nxt] = j
    last = min(range(k), key=lambda j: (dp[full][j] + c.end[j], j))
    order = []
    mask = full
    j = last
    while j != -1:
        order.append(j)
        previous = parent[mask][j]
        mask ^= 1 << j
        j = previous
    order.reverse()
    return order


def nearest_neighbour(c):
    left = set(range(c.size))
    order = []
    cur = None
    while left:
        if cur is None:
            nxt = min(left, key=lambda j: (c.start[j], j))
        else:
            nxt = min(left, key=lambda j: (c.dist[cur][j], j))
        order.append(nxt)
        left.remove(nxt)
        cur = nxt
    return order


def two_opt(c, order):
    """Improve an open path by reversing segments until no reversal shortens it."""
    best = c.cost(order)
    k = len(order)
    improved = True
    while improved:
        improved = False
        for i in range(k - 1):
            for j in range(i + 1, k):
                candidate = order[:i] + order[i:j + 1][::-1] + order[j + 1:]
                value = c.cost(candidate)
                if value < best:
                    order = candidate
                    best = value
                    improved = True
    return order
