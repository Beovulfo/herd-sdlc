"""Open-path TSP heuristic: start -> every pick (any order) -> end.

Nodes are indices into a cost matrix D. The start and end nodes stay fixed at the
two ends of the sequence. Method: nearest-neighbour construction (plus an optional
given initial path), then 2-opt and Or-opt local search, then iterated local search
with double-bridge kicks. Deterministic for a given seed.
"""
from __future__ import annotations

import random

EPS = 1e-9


def path_cost(D, path) -> float:
    return sum(D[a][b] for a, b in zip(path, path[1:]))


def nearest_neighbour(D, start, picks, end) -> list:
    left = set(picks)
    cur = start
    path = [start]
    while left:
        nxt = min(left, key=lambda j: (D[cur][j], j))
        left.remove(nxt)
        path.append(nxt)
        cur = nxt
    path.append(end)
    return path


def two_opt(D, p: list) -> list:
    """Reverse inner segments while that shortens the path. Endpoints never move."""
    improved = True
    m = len(p)
    while improved:
        improved = False
        for i in range(1, m - 2):
            for j in range(i + 1, m - 1):
                a, b, c, d = p[i - 1], p[i], p[j], p[j + 1]
                if D[a][c] + D[b][d] < D[a][b] + D[c][d] - EPS:
                    p[i:j + 1] = p[i:j + 1][::-1]
                    improved = True
    return p


def or_opt(D, p: list) -> list:
    """Move segments of 1..3 picks to a better place (optionally reversed)."""
    improved = True
    while improved:
        improved = False
        for seg_len in (1, 2, 3):
            i = 1
            while i + seg_len <= len(p) - 1:
                seg = p[i:i + seg_len]
                prev, nxt = p[i - 1], p[i + seg_len]
                gain = D[prev][seg[0]] + D[seg[-1]][nxt] - D[prev][nxt]
                rest = p[:i] + p[i + seg_len:]
                best = None
                for k in range(len(rest) - 1):
                    u, v = rest[k], rest[k + 1]
                    fwd = D[u][seg[0]] + D[seg[-1]][v] - D[u][v]
                    rev = D[u][seg[-1]] + D[seg[0]][v] - D[u][v]
                    add = min(fwd, rev)
                    if add < gain - EPS and (best is None or add < best[0]):
                        best = (add, k, rev < fwd)
                if best is not None:
                    _, k, reverse = best
                    s = seg[::-1] if reverse else seg
                    p[:] = rest[:k + 1] + s + rest[k + 1:]
                    improved = True
                i += 1
    return p


def local_search(D, p: list) -> list:
    while True:
        before = path_cost(D, p)
        two_opt(D, p)
        or_opt(D, p)
        if path_cost(D, p) >= before - EPS:
            return p


def double_bridge(p: list, rng: random.Random) -> list:
    m = len(p)
    if m < 4:
        return p[:]
    a, b, c = sorted(rng.sample(range(1, m), 3))
    return p[:a] + p[b:c] + p[a:b] + p[c:]


def solve_path(D, start, picks, end, iterations=200, seed=0, initial=None):
    """Return (path, cost) visiting all `picks` between `start` and `end`."""
    picks = list(picks)
    if not picks:
        return [start, end], D[start][end]
    starts = [nearest_neighbour(D, start, picks, end)]
    if initial is not None:
        starts.append(list(initial))
    best, best_cost = None, None
    for s in starts:
        p = local_search(D, s)
        c = path_cost(D, p)
        if best is None or c < best_cost - EPS:
            best, best_cost = p, c
    rng = random.Random(seed)
    cur, cur_cost = best, best_cost
    for _ in range(iterations):
        cand = local_search(D, double_bridge(cur, rng))
        c = path_cost(D, cand)
        if c < cur_cost - EPS:
            cur, cur_cost = cand, c
    return cur, cur_cost
