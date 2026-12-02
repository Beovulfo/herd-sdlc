"""Shortest walking paths on the store grid (Dijkstra, 8-connected).

Diagonal steps are only allowed when both orthogonal neighbours are walkable,
so the walker never cuts through a shelf corner. Trees are cached per source
cell, so the distance matrix for N stops costs N+2 searches.
"""
from __future__ import annotations

import heapq
import math

from .store import Store

SQRT2 = math.sqrt(2.0)
NEIGHBOURS = (
    (1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
    (1, 1, SQRT2), (1, -1, SQRT2), (-1, 1, SQRT2), (-1, -1, SQRT2),
)


class Unreachable(ValueError):
    pass


class PathFinder:
    def __init__(self, store: Store) -> None:
        self.store = store
        self._w = store.width
        self._h = store.height
        self._walk = [
            store.is_walkable(i % self._w, i // self._w)
            for i in range(self._w * self._h)
        ]
        self._trees: dict[int, tuple[list[float], list[int]]] = {}

    def _flat(self, cell: tuple[int, int]) -> int:
        return cell[1] * self._w + cell[0]

    def _tree(self, src: tuple[int, int]) -> tuple[list[float], list[int]]:
        s = self._flat(src)
        cached = self._trees.get(s)
        if cached is not None:
            return cached
        w, h, walk = self._w, self._h, self._walk
        dist = [math.inf] * (w * h)
        parent = [-1] * (w * h)
        dist[s] = 0.0
        heap = [(0.0, s)]
        while heap:
            d, u = heapq.heappop(heap)
            if d > dist[u]:
                continue
            ux, uy = u % w, u // w
            for dx, dy, cost in NEIGHBOURS:
                vx, vy = ux + dx, uy + dy
                if not (0 <= vx < w and 0 <= vy < h):
                    continue
                v = vy * w + vx
                if not walk[v]:
                    continue
                if dx and dy and not (walk[uy * w + vx] and walk[vy * w + ux]):
                    continue  # no corner cutting
                nd = d + cost
                if nd < dist[v]:
                    dist[v] = nd
                    parent[v] = u
                    heapq.heappush(heap, (nd, v))
        self._trees[s] = (dist, parent)
        return dist, parent

    def distance_m(self, a: tuple[int, int], b: tuple[int, int]) -> float:
        dist, _ = self._tree(a)
        d = dist[self._flat(b)]
        if d == math.inf:
            raise Unreachable(f"no walkable path from {a} to {b}")
        return d * self.store.cell_size_m

    def cell_path(self, a: tuple[int, int], b: tuple[int, int]) -> list[tuple[int, int]]:
        """Cells from a to b inclusive (a first)."""
        dist, parent = self._tree(a)
        target = self._flat(b)
        if dist[target] == math.inf:
            raise Unreachable(f"no walkable path from {a} to {b}")
        start = self._flat(a)
        cells = []
        cur = target
        while cur != -1:
            cells.append((cur % self._w, cur // self._w))
            if cur == start:
                break
            cur = parent[cur]
        cells.reverse()
        return cells

    def matrix(self, points: list[tuple[int, int]]) -> list[list[float]]:
        """Symmetric walking-distance matrix in metres."""
        n = len(points)
        m = [[0.0] * n for _ in range(n)]
        for i, a in enumerate(points):
            for j in range(i + 1, n):
                d = self.distance_m(a, points[j])
                m[i][j] = d
                m[j][i] = d
        return m
