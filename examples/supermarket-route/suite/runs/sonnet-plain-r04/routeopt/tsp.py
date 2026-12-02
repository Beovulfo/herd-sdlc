"""Open-path TSP with fixed endpoints: node 0 = start, node n+1 = end,
nodes 1..n = stops. Exact (Held-Karp) for small n, otherwise
greedy insertion + 2-opt + Or-opt local search with iterated perturbation."""
import random
import time

EXACT_LIMIT = 12


def tour_cost(D, tour):
    return sum(D[a][b] for a, b in zip(tour, tour[1:]))


def held_karp(D, n):
    if n == 0:
        return [0, 1]
    end = n + 1
    full = 1 << n
    inf = float("inf")
    dp = [[inf] * n for _ in range(full)]
    par = [[-1] * n for _ in range(full)]
    for j in range(n):
        dp[1 << j][j] = D[0][j + 1]
    for m in range(1, full):
        row = dp[m]
        for j in range(n):
            c = row[j]
            if c == inf or not (m >> j) & 1:
                continue
            for k in range(n):
                if (m >> k) & 1:
                    continue
                nm = m | (1 << k)
                nc = c + D[j + 1][k + 1]
                if nc < dp[nm][k]:
                    dp[nm][k] = nc
                    par[nm][k] = j
    m = full - 1
    j = min(range(n), key=lambda j: dp[m][j] + D[j + 1][end])
    seq = []
    while j != -1:
        seq.append(j + 1)
        pj = par[m][j]
        m ^= 1 << j
        j = pj
    return [0] + seq[::-1] + [end]


def _insertion(D, n):
    tour = [0, n + 1]
    rest = set(range(1, n + 1))
    while rest:
        best = (float("inf"), None, None)
        for s in rest:
            for i in range(len(tour) - 1):
                a, b = tour[i], tour[i + 1]
                c = D[a][s] + D[s][b] - D[a][b]
                if c < best[0]:
                    best = (c, s, i + 1)
        _, s, pos = best
        tour.insert(pos, s)
        rest.discard(s)
    return tour


def _two_opt(D, t):
    improved = False
    n = len(t)
    for i in range(1, n - 2):
        for j in range(i + 1, n - 1):
            a, b, c, d = t[i - 1], t[i], t[j], t[j + 1]
            if D[a][c] + D[b][d] < D[a][b] + D[c][d] - 1e-9:
                t[i:j + 1] = t[i:j + 1][::-1]
                improved = True
    return improved


def _or_opt(D, t):
    improved = False
    for seglen in (1, 2, 3):
        i = 1
        while i + seglen <= len(t) - 1:
            seg = t[i:i + seglen]
            prev, nxt = t[i - 1], t[i + seglen]
            gain = D[prev][seg[0]] + D[seg[-1]][nxt] - D[prev][nxt]
            rest = t[:i] + t[i + seglen:]
            best, bp, brev = 1e-9, None, False
            for p in range(len(rest) - 1):
                a, b = rest[p], rest[p + 1]
                base = D[a][b]
                c1 = D[a][seg[0]] + D[seg[-1]][b] - base
                c2 = D[a][seg[-1]] + D[seg[0]][b] - base
                if gain - c1 > best:
                    best, bp, brev = gain - c1, p, False
                if gain - c2 > best:
                    best, bp, brev = gain - c2, p, True
            if bp is not None:
                s = seg[::-1] if brev else seg
                t[:] = rest[:bp + 1] + s + rest[bp + 1:]
                improved = True
            i += 1
    return improved


def _local(D, t):
    while _two_opt(D, t) | _or_opt(D, t):
        pass
    return t


def solve(D, n, time_limit=1.0, seed=0):
    """Return best tour [0, s1..sn, n+1] found."""
    if n <= EXACT_LIMIT:
        return held_karp(D, n)
    rng = random.Random(seed)
    best = _local(D, _insertion(D, n))
    best_c = tour_cost(D, best)
    cur, cur_c = best[:], best_c
    deadline = time.monotonic() + time_limit
    while time.monotonic() < deadline:
        t = cur[:]
        # double-bridge perturbation on the interior
        inner = t[1:-1]
        if len(inner) >= 8:
            a, b, c = sorted(rng.sample(range(1, len(inner)), 3))
            inner = inner[:a] + inner[b:c] + inner[a:b] + inner[c:]
        else:
            rng.shuffle(inner)
        t = [0] + inner + [n + 1]
        _local(D, t)
        c = tour_cost(D, t)
        if c < cur_c - 1e-9:
            cur, cur_c = t, c
            if c < best_c:
                best, best_c = t[:], c
    return best
