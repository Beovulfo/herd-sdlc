"""Open-path TSP solver: start fixed at the entrance, end fixed at the checkout.

Input is a distance matrix ``d`` (n+2 by n+2): index 0 is the entrance, 1..n are the
basket items, n+1 is the checkout. Output is the visiting order of items 1..n that
minimises the total walking distance.

* n <= EXACT_LIMIT: Held-Karp dynamic programming, provably optimal.
* larger n: nearest-neighbour construction, then 2-opt and Or-opt local search,
  refined by iterated local search (random segment-swap kicks, accept improvements only).
  Deterministic for a given seed.
"""

from __future__ import annotations

import random

EXACT_LIMIT = 10
_EPS = 1e-9

Matrix = list[list[float]]


def optimise_order(d: Matrix, n: int, seed: int = 0, ils_iterations: int = 200) -> list[int]:
    if n <= 0:
        return []
    if n == 1:
        return [1]
    if n <= EXACT_LIMIT:
        return _held_karp(d, n)

    rng = random.Random(seed)
    seq = [0] + _nearest_neighbour(d, n) + [n + 1]
    _local_search(seq, d)
    best, best_cost = seq[:], path_cost(seq, d)
    cur, cur_cost = best[:], best_cost

    m = len(seq)
    for _ in range(ils_iterations):
        # Swap two adjacent interior segments: a classic double-bridge style kick.
        a, b, c = sorted(rng.sample(range(1, m), 3))
        cand = cur[:a] + cur[b:c] + cur[a:b] + cur[c:]
        _local_search(cand, d)
        cost = path_cost(cand, d)
        if cost < cur_cost - _EPS:
            cur, cur_cost = cand, cost
            if cost < best_cost - _EPS:
                best, best_cost = cand[:], cost
    return best[1:-1]


def path_cost(seq: list[int], d: Matrix) -> float:
    return sum(d[seq[k]][seq[k + 1]] for k in range(len(seq) - 1))


def _nearest_neighbour(d: Matrix, n: int) -> list[int]:
    remaining = set(range(1, n + 1))
    cur = 0
    order: list[int] = []
    while remaining:
        nxt = min(remaining, key=lambda k: d[cur][k])
        order.append(nxt)
        remaining.remove(nxt)
        cur = nxt
    return order


def _held_karp(d: Matrix, n: int) -> list[int]:
    full = 1 << n
    inf = float("inf")
    dp = [[inf] * n for _ in range(full)]
    parent = [[-1] * n for _ in range(full)]
    for j in range(n):
        dp[1 << j][j] = d[0][j + 1]
    for mask in range(1, full):
        for j in range(n):
            cur = dp[mask][j]
            if cur == inf or not (mask >> j) & 1:
                continue
            for k in range(n):
                if (mask >> k) & 1:
                    continue
                nm = mask | (1 << k)
                val = cur + d[j + 1][k + 1]
                if val < dp[nm][k]:
                    dp[nm][k] = val
                    parent[nm][k] = j

    last = full - 1
    best_j, best = -1, inf
    for j in range(n):
        val = dp[last][j] + d[j + 1][n + 1]
        if val < best:
            best, best_j = val, j

    order: list[int] = []
    mask, j = last, best_j
    while j != -1:
        order.append(j + 1)
        prev = parent[mask][j]
        mask ^= 1 << j
        j = prev
    order.reverse()
    return order


def _local_search(seq: list[int], d: Matrix) -> None:
    """In-place 2-opt and Or-opt until no improving move exists. seq[0] and seq[-1] stay fixed."""
    improved = True
    while improved:
        improved = False
        m = len(seq)

        # 2-opt: reverse seq[i..j]
        for i in range(1, m - 2):
            for j in range(i + 1, m - 1):
                a, b, c, e = seq[i - 1], seq[i], seq[j], seq[j + 1]
                delta = d[a][c] + d[b][e] - d[a][b] - d[c][e]
                if delta < -_EPS:
                    seq[i : j + 1] = seq[i : j + 1][::-1]
                    improved = True

        # Or-opt: move a segment of 1..3 items elsewhere, optionally reversed.
        for seg_len in (1, 2, 3):
            i = 1
            while i + seg_len - 1 <= m - 2:
                m = len(seq)
                prev, first = seq[i - 1], seq[i]
                last, nxt = seq[i + seg_len - 1], seq[i + seg_len]
                saving = d[prev][first] + d[last][nxt] - d[prev][nxt]
                best_delta, best_k, best_rev = -_EPS, None, False
                for k in range(0, m - 1):
                    if i - 1 <= k <= i + seg_len - 1:
                        continue
                    p, q = seq[k], seq[k + 1]
                    base = d[p][q]
                    fwd = d[p][first] + d[last][q] - base - saving
                    rev = d[p][last] + d[first][q] - base - saving
                    if fwd < best_delta:
                        best_delta, best_k, best_rev = fwd, k, False
                    if rev < best_delta:
                        best_delta, best_k, best_rev = rev, k, True
                if best_k is not None:
                    seg = seq[i : i + seg_len]
                    if best_rev:
                        seg = seg[::-1]
                    rest = seq[:i] + seq[i + seg_len :]
                    k = best_k
                    pos = k + 1 if k < i else k - seg_len + 1
                    seq[:] = rest[:pos] + seg + rest[pos:]
                    improved = True
                i += 1
