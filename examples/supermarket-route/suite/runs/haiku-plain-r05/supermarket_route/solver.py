"""Visit-order solver: open path  start -> all stops -> end.

Nodes are indexed 0 = entrance, 1..n = stops, n+1 = checkout. Each solver
returns a sequence of node indices that starts with 0, ends with n+1 and
visits every stop exactly once.

* n <= EXACT_LIMIT: Held-Karp dynamic programming (provably optimal).
* larger n: cheapest-insertion and nearest-neighbour starts, each polished by
  2-opt and Or-opt local search; the best result is kept.
"""
from __future__ import annotations

import math

EXACT_LIMIT = 10
_EPS = 1e-9


def path_cost(d: list[list[float]], seq: list[int]) -> float:
    return sum(d[seq[k]][seq[k + 1]] for k in range(len(seq) - 1))


def solve_exact(d: list[list[float]], n: int) -> list[int]:
    end = n + 1
    if n == 0:
        return [0, end]
    full = (1 << n) - 1
    inf = math.inf
    dp = [[inf] * n for _ in range(1 << n)]
    par = [[-1] * n for _ in range(1 << n)]
    for j in range(n):
        dp[1 << j][j] = d[0][j + 1]
    for mask in range(1, 1 << n):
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
                    par[nm][k] = j
    best, last = inf, -1
    for j in range(n):
        v = dp[full][j] + d[j + 1][end]
        if v < best:
            best, last = v, j
    stops: list[int] = []
    mask, j = full, last
    while j != -1:
        stops.append(j + 1)
        pj = par[mask][j]
        mask ^= 1 << j
        j = pj
    return [0] + stops[::-1] + [end]


def _nearest_neighbour(d: list[list[float]], n: int) -> list[int]:
    seq = [0]
    remaining = set(range(1, n + 1))
    while remaining:
        cur = seq[-1]
        nxt = min(remaining, key=lambda v: d[cur][v])
        seq.append(nxt)
        remaining.remove(nxt)
    seq.append(n + 1)
    return seq


def _cheapest_insertion(d: list[list[float]], n: int) -> list[int]:
    seq = [0, n + 1]
    remaining = set(range(1, n + 1))
    while remaining:
        best_cost, best_node, best_pos = math.inf, -1, -1
        for node in remaining:
            for pos in range(len(seq) - 1):
                a, b = seq[pos], seq[pos + 1]
                c = d[a][node] + d[node][b] - d[a][b]
                if c < best_cost:
                    best_cost, best_node, best_pos = c, node, pos + 1
        seq.insert(best_pos, best_node)
        remaining.remove(best_node)
    return seq


def _two_opt(d: list[list[float]], s: list[int]) -> bool:
    improved = False
    m = len(s)
    for i in range(1, m - 2):
        for j in range(i + 1, m - 1):
            a, b = s[i - 1], s[i]
            c, e = s[j], s[j + 1]
            delta = d[a][c] + d[b][e] - d[a][b] - d[c][e]
            if delta < -_EPS:
                s[i : j + 1] = reversed(s[i : j + 1])
                improved = True
    return improved


def _or_opt(d: list[list[float]], s: list[int]) -> bool:
    """Move segments of 1..3 stops to a better place (optionally reversed)."""
    improved = False
    for seg_len in (1, 2, 3):
        i = 1
        while i + seg_len <= len(s) - 1:
            seg = s[i : i + seg_len]
            prev, nxt = s[i - 1], s[i + seg_len]
            removal_gain = d[prev][seg[0]] + d[seg[-1]][nxt] - d[prev][nxt]
            rest = s[:i] + s[i + seg_len :]
            best_delta, best_k, best_rev = -_EPS, None, False
            for k in range(len(rest) - 1):
                p, q = rest[k], rest[k + 1]
                base = d[p][q]
                fwd = d[p][seg[0]] + d[seg[-1]][q] - base - removal_gain
                rev = d[p][seg[-1]] + d[seg[0]][q] - base - removal_gain
                if fwd < best_delta:
                    best_delta, best_k, best_rev = fwd, k, False
                if rev < best_delta:
                    best_delta, best_k, best_rev = rev, k, True
            if best_k is not None:
                block = list(reversed(seg)) if best_rev else seg
                s[:] = rest[: best_k + 1] + block + rest[best_k + 1 :]
                improved = True
            i += 1
    return improved


def _local_search(d: list[list[float]], s: list[int]) -> list[int]:
    improved = True
    while improved:
        improved = _two_opt(d, s)
        improved = _or_opt(d, s) or improved
    return s


def solve_heuristic(d: list[list[float]], n: int) -> list[int]:
    if n == 0:
        return [0, n + 1]
    candidates = [
        _local_search(d, _cheapest_insertion(d, n)),
        _local_search(d, _nearest_neighbour(d, n)),
    ]
    return min(candidates, key=lambda s: path_cost(d, s))


def optimize_order(d: list[list[float]], n: int) -> list[int]:
    return solve_exact(d, n) if n <= EXACT_LIMIT else solve_heuristic(d, n)
