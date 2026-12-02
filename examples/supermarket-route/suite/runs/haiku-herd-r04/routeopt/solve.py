"""Order the picks. Stop 0 is the start S; stops 1..n are the picks, in list order."""

from __future__ import annotations

EXACT_MAX = 8  # up to this many picks, the best order is found exactly (Held-Karp)


def tour_len(dist_matrix, order) -> int:
    """Steps for S -> each pick in order -> back to S."""
    total = 0
    prev = 0
    for stop in order:
        total += dist_matrix[prev][stop]
        prev = stop
    return total + dist_matrix[prev][0]


def exact(dist_matrix) -> list:
    """Shortest tour by dynamic programming over subsets. Exact, for small n."""
    n = len(dist_matrix) - 1
    inf = float("inf")
    full = (1 << n) - 1
    best = [[inf] * n for _ in range(1 << n)]
    parent = [[-1] * n for _ in range(1 << n)]
    for j in range(n):
        best[1 << j][j] = dist_matrix[0][j + 1]
    for mask in range(1, 1 << n):
        for j in range(n):
            if not (mask >> j) & 1 or best[mask][j] == inf:
                continue
            for k in range(n):
                if (mask >> k) & 1:
                    continue
                nmask = mask | (1 << k)
                cand = best[mask][j] + dist_matrix[j + 1][k + 1]
                if cand < best[nmask][k]:
                    best[nmask][k] = cand
                    parent[nmask][k] = j
    last = min(range(n), key=lambda j: (best[full][j] + dist_matrix[j + 1][0], j))
    order = []
    mask = full
    j = last
    while j != -1:
        order.append(j + 1)
        prev = parent[mask][j]
        mask ^= 1 << j
        j = prev
    order.reverse()
    return order


def nearest(dist_matrix) -> list:
    """Nearest-neighbour order from S."""
    remaining = set(range(1, len(dist_matrix)))
    order = []
    cur = 0
    while remaining:
        nxt = min(remaining, key=lambda s: (dist_matrix[cur][s], s))
        order.append(nxt)
        remaining.discard(nxt)
        cur = nxt
    return order


def two_opt(dist_matrix, order) -> list:
    """Improve a tour by reversing segments until no reversal shortens it. Start S stays fixed."""
    tour = [0] + list(order)
    m = len(tour)
    improved = True
    while improved:
        improved = False
        for i in range(1, m - 1):
            for j in range(i + 1, m):
                a, b = tour[i - 1], tour[i]
                c, d = tour[j], tour[(j + 1) % m]
                delta = dist_matrix[a][c] + dist_matrix[b][d] - dist_matrix[a][b] - dist_matrix[c][d]
                if delta < 0:
                    tour[i:j + 1] = reversed(tour[i:j + 1])
                    improved = True
    return tour[1:]


def best_order(dist_matrix, list_order) -> list:
    """Best pick order found. Never longer than the list order."""
    n = len(dist_matrix) - 1
    if n <= EXACT_MAX:
        order = exact(dist_matrix)
    else:
        order = two_opt(dist_matrix, nearest(dist_matrix))
    if tour_len(dist_matrix, order) > tour_len(dist_matrix, list_order):
        order = list(list_order)
    return order
