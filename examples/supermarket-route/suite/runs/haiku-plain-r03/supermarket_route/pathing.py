"""Exact walking distances on the store grid.

Movement is 4-connected (one step = one cell = `cell_size_m` metres). Distances come
from breadth-first search, so they are exact shortest walking distances for any layout.
Per-source distance fields are kept in a small LRU cache.
"""
from __future__ import annotations

import math
from array import array
from collections import OrderedDict

from .store import Store

UNREACHABLE = -1


class WalkDistances:
    def __init__(self, store: Store, cache_size: int = 256):
        self.store = store
        self.cache_size = max(1, cache_size)
        self._fields: OrderedDict = OrderedDict()
        self.bfs_runs = 0

    def field(self, source: int) -> array:
        """Distance (in cells) from `source` to every cell; UNREACHABLE where not reachable."""
        cached = self._fields.get(source)
        if cached is not None:
            self._fields.move_to_end(source)
            return cached
        dist = self._bfs(source)
        self.bfs_runs += 1
        self._fields[source] = dist
        if len(self._fields) > self.cache_size:
            self._fields.popitem(last=False)
        return dist

    def distance(self, a: int, b: int) -> float:
        d = self.field(a)[b]
        return math.inf if d == UNREACHABLE else float(d)

    def matrix(self, cells) -> list:
        """Symmetric distance matrix (in cells) between the given cells."""
        out = []
        for a in cells:
            f = self.field(a)
            out.append([math.inf if f[b] == UNREACHABLE else float(f[b]) for b in cells])
        return out

    def path(self, a: int, b: int) -> list:
        """A shortest cell path from a to b (inclusive), walked by descending the distance field."""
        f = self.field(b)
        if f[a] == UNREACHABLE:
            raise ValueError(f"cell {self.store.xy(b)} is not reachable from {self.store.xy(a)}")
        out = [a]
        cur = a
        while cur != b:
            want = f[cur] - 1
            for nb in self._neighbours(cur):
                if f[nb] == want:
                    cur = nb
                    break
            else:  # pragma: no cover - cannot happen for a valid BFS field
                raise RuntimeError("broken distance field")
            out.append(cur)
        return out

    def _neighbours(self, cell: int):
        w, n = self.store.width, self.store.n_cells
        col = cell % w
        if col > 0:
            yield cell - 1
        if col < w - 1:
            yield cell + 1
        if cell >= w:
            yield cell - w
        if cell < n - w:
            yield cell + w

    def _bfs(self, source: int) -> array:
        s = self.store
        w, n, walk = s.width, s.n_cells, s.walkable
        dist = array("i", [UNREACHABLE]) * n
        dist[source] = 0
        queue = [source]
        for cur in queue:
            nd = dist[cur] + 1
            col = cur % w
            if col > 0:
                nb = cur - 1
                if walk[nb] and dist[nb] == UNREACHABLE:
                    dist[nb] = nd
                    queue.append(nb)
            if col < w - 1:
                nb = cur + 1
                if walk[nb] and dist[nb] == UNREACHABLE:
                    dist[nb] = nd
                    queue.append(nb)
            if cur >= w:
                nb = cur - w
                if walk[nb] and dist[nb] == UNREACHABLE:
                    dist[nb] = nd
                    queue.append(nb)
            if cur < n - w:
                nb = cur + w
                if walk[nb] and dist[nb] == UNREACHABLE:
                    dist[nb] = nd
                    queue.append(nb)
        return dist
