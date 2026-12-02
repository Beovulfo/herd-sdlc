"""Walking distances on the store grid and stop-order optimisation.

Distances are true walking distances: 8-connected moves, diagonal moves only
when both orthogonal neighbours are walkable (no corner cutting through
shelves), and no movement through walls, shelves or fixtures.

Stop ordering is a shortest Hamiltonian path with fixed start (entrance) and
end (packing point). Up to ``EXACT_LIMIT`` products it is solved exactly with
Held-Karp dynamic programming; above that a multi-start 2-opt + Or-opt local
search is used.
"""
from __future__ import annotations

import heapq
import random
from typing import Iterable

from .store import Cell, StoreMap, octile_m

INF = float("inf")
EXACT_LIMIT = 12  # Held-Karp is O(2^n n^2); keep n small

_MOVES = (
    (1, 0, 1.0),
    (-1, 0, 1.0),
    (0, 1, 1.0),
    (0, -1, 1.0),
    (1, 1, 2.0**0.5),
    (1, -1, 2.0**0.5),
    (-1, 1, 2.0**0.5),
    (-1, -1, 2.0**0.5),
)


def _neighbours(store: StoreMap, cell: Cell) -> tuple[tuple[Cell, float], ...]:
    """Walkable 8-neighbours with move costs (cached per cell: the map is static)."""
    cache = store.neighbour_cache
    hit = cache.get(cell)
    if hit is not None:
        return hit
    x, y = cell
    walk = store.is_walkable
    out = []
    for dx, dy, w in _MOVES:
        nxt = (x + dx, y + dy)
        if not walk(nxt):
            continue
        if dx and dy and not (walk((x + dx, y)) and walk((x, y + dy))):
            continue  # do not squeeze diagonally between two obstacles
        out.append((nxt, w))
    result = tuple(out)
    cache[cell] = result
    return result


def shortest_path(store: StoreMap, src: Cell, dst: Cell) -> tuple[float, list[Cell]] | None:
    """A* shortest walking path. Returns (distance_m, cells) or None if unreachable."""
    cs = store.cell_size_m
    g: dict[Cell, float] = {src: 0.0}
    parent: dict[Cell, Cell | None] = {src: None}
    closed: set[Cell] = set()
    heap: list[tuple[float, float, Cell]] = [(octile_m(src, dst, cs), 0.0, src)]
    while heap:
        _, gc, cur = heapq.heappop(heap)
        if cur in closed:
            continue
        if cur == dst:
            path = [cur]
            while parent[path[-1]] is not None:
                path.append(parent[path[-1]])
            path.reverse()
            return gc, path
        closed.add(cur)
        for nxt, w in _neighbours(store, cur):
            ng = gc + w * cs
            if ng < g.get(nxt, INF):
                g[nxt] = ng
                parent[nxt] = cur
                heapq.heappush(heap, (ng + octile_m(nxt, dst, cs), ng, nxt))
    return None


def distances_from(store: StoreMap, src: Cell, targets: Iterable[Cell]) -> dict[Cell, float]:
    """Dijkstra from ``src`` that stops once every reachable target is settled."""
    cs = store.cell_size_m
    remaining = set(targets)
    found: dict[Cell, float] = {}
    if src in remaining:
        found[src] = 0.0
        remaining.discard(src)
    dist: dict[Cell, float] = {src: 0.0}
    settled: set[Cell] = set()
    heap: list[tuple[float, Cell]] = [(0.0, src)]
    while heap and remaining:
        d, cur = heapq.heappop(heap)
        if cur in settled:
            continue
        settled.add(cur)
        if cur in remaining:
            found[cur] = d
            remaining.discard(cur)
        for nxt, w in _neighbours(store, cur):
            nd = d + w * cs
            if nd < dist.get(nxt, INF):
                dist[nxt] = nd
                heapq.heappush(heap, (nd, nxt))
    return found


def distance_matrix(store: StoreMap, cells: list[Cell]) -> list[list[float]]:
    """Symmetric walking-distance matrix (metres) between the given cells."""
    n = len(cells)
    mat = [[0.0] * n for _ in range(n)]
    for i in range(n - 1):
        later = cells[i + 1 :]
        found = distances_from(store, cells[i], later)
        for j in range(i + 1, n):
            d = found.get(cells[j], INF)
            mat[i][j] = mat[j][i] = d
    return mat


# ------------------------------------------------------------- stop ordering
def route_cost(mat: list[list[float]], seq: list[int]) -> float:
    return sum(mat[seq[k]][seq[k + 1]] for k in range(len(seq) - 1))


def held_karp(mat: list[list[float]]) -> list[int]:
    """Exact shortest path 0 -> ... -> (m-1) visiting all nodes in between."""
    m = len(mat)
    end = m - 1
    mids = list(range(1, m - 1))
    n = len(mids)
    if n == 0:
        return [0, end]
    full = 1 << n
    dp = [[INF] * n for _ in range(full)]
    parent = [[-1] * n for _ in range(full)]
    for j, node in enumerate(mids):
        dp[1 << j][j] = mat[0][node]
    for mask in range(1, full):
        for j in range(n):
            cur = dp[mask][j]
            if cur == INF or not (mask >> j) & 1:
                continue
            for k in range(n):
                if (mask >> k) & 1:
                    continue
                nmask = mask | (1 << k)
                cand = cur + mat[mids[j]][mids[k]]
                if cand < dp[nmask][k]:
                    dp[nmask][k] = cand
                    parent[nmask][k] = j
    last = full - 1
    best, best_j = INF, -1
    for j in range(n):
        c = dp[last][j] + mat[mids[j]][end]
        if c < best:
            best, best_j = c, j
    if best_j < 0:
        raise ValueError("some stops are unreachable from the entrance")
    order: list[int] = []
    mask, j = last, best_j
    while j != -1:
        order.append(mids[j])
        pj = parent[mask][j]
        mask ^= 1 << j
        j = pj
    order.reverse()
    return [0] + order + [end]


def _local_search(mat: list[list[float]], seq: list[int]) -> list[int]:
    """2-opt and Or-opt (segments of 1..3) on a path with fixed endpoints."""
    improved = True
    while improved:
        improved = False
        L = len(seq)
        # 2-opt: reverse seq[i..j] inside the interior
        for i in range(1, L - 2):
            for j in range(i + 1, L - 1):
                a, b, c, d = seq[i - 1], seq[i], seq[j], seq[j + 1]
                if mat[a][c] + mat[b][d] < mat[a][b] + mat[c][d] - 1e-9:
                    seq[i : j + 1] = seq[i : j + 1][::-1]
                    improved = True
        # Or-opt: move a short interior segment to its best position elsewhere
        for seglen in (1, 2, 3):
            i = 1
            while i + seglen <= len(seq) - 1:
                seg = seq[i : i + seglen]
                prev, nxt = seq[i - 1], seq[i + seglen]
                removal_gain = mat[prev][seg[0]] + mat[seg[-1]][nxt] - mat[prev][nxt]
                rest = seq[:i] + seq[i + seglen :]
                best_gain, best_pos, best_rev = 1e-9, None, False
                for p in range(len(rest) - 1):
                    u, v = rest[p], rest[p + 1]
                    base = mat[u][v]
                    fwd = mat[u][seg[0]] + mat[seg[-1]][v] - base
                    rev = mat[u][seg[-1]] + mat[seg[0]][v] - base
                    gain_f = removal_gain - fwd
                    gain_r = removal_gain - rev
                    if gain_f > best_gain:
                        best_gain, best_pos, best_rev = gain_f, p, False
                    if gain_r > best_gain:
                        best_gain, best_pos, best_rev = gain_r, p, True
                if best_pos is not None:
                    ins = seg[::-1] if best_rev else seg
                    seq = rest[: best_pos + 1] + ins + rest[best_pos + 1 :]
                    improved = True
                i += 1
    return seq


def heuristic_route(mat: list[list[float]], restarts: int = 8, seed: int = 0) -> list[int]:
    end = len(mat) - 1
    mids = list(range(1, end))
    rng = random.Random(seed)

    # Greedy nearest-neighbour start
    nn = [0]
    left = set(mids)
    while left:
        cur = nn[-1]
        nxt = min(left, key=lambda k: (mat[cur][k], k))
        nn.append(nxt)
        left.remove(nxt)
    nn.append(end)

    best_seq = _local_search(mat, list(nn))
    best_cost = route_cost(mat, best_seq)
    for _ in range(max(0, restarts - 1)):
        order = mids[:]
        rng.shuffle(order)
        seq = _local_search(mat, [0] + order + [end])
        cost = route_cost(mat, seq)
        if cost < best_cost:
            best_seq, best_cost = seq, cost
    return best_seq


def optimal_order(mat: list[list[float]], restarts: int = 8, seed: int = 0) -> list[int]:
    """Best visiting order: exact for small lists, heuristic for large ones."""
    if len(mat) - 2 <= EXACT_LIMIT:
        return held_karp(mat)
    return heuristic_route(mat, restarts=restarts, seed=seed)
