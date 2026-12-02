"""Shortest paths on the 8-connected store grid (no corner cutting)."""
import heapq
from math import sqrt

R2 = sqrt(2.0)


class Grid:
    def __init__(self, store):
        self.w, self.h = store.w, store.h
        self.pw = store.w + 2                      # padded so no bounds checks needed
        self.free = bytearray((store.w + 2) * (store.h + 2))
        for y, row in enumerate(store.rows):
            base = (y + 1) * self.pw + 1
            for x, c in enumerate(row):
                if c != "#":
                    self.free[base + x] = 1
        p = self.pw
        self.ortho = (1, -1, p, -p)
        self.diag = ((1, p), (1, -p), (-1, p), (-1, -p))

    def idx(self, cell):
        return (cell[1] + 1) * self.pw + cell[0] + 1

    def cell(self, i):
        return (i % self.pw - 1, i // self.pw - 1)

    def search(self, src, targets=None, want_prev=False):
        """Dijkstra from cell index `src`. Stops early once all `targets`
        (cell indices) are settled. Returns (dist list, prev list|None)."""
        free, ortho, diag = self.free, self.ortho, self.diag
        inf = float("inf")
        dist = [inf] * len(free)
        prev = [-1] * len(free) if want_prev else None
        dist[src] = 0.0
        heap = [(0.0, src)]
        remaining = set(targets) if targets else None
        pop, push = heapq.heappop, heapq.heappush
        while heap:
            d, u = pop(heap)
            if d > dist[u]:
                continue
            if remaining is not None:
                remaining.discard(u)
                if not remaining:
                    break
            for o in ortho:
                v = u + o
                if free[v]:
                    nd = d + 1.0
                    if nd < dist[v]:
                        dist[v] = nd
                        if prev is not None:
                            prev[v] = u
                        push(heap, (nd, v))
            for o1, o2 in diag:
                if free[u + o1] and free[u + o2]:
                    v = u + o1 + o2
                    if free[v]:
                        nd = d + R2
                        if nd < dist[v]:
                            dist[v] = nd
                            if prev is not None:
                                prev[v] = u
                            push(heap, (nd, v))
        return dist, prev

    def path(self, a, b):
        """Cells from a to b inclusive (cell tuples)."""
        ia, ib = self.idx(a), self.idx(b)
        if ia == ib:
            return [a]
        dist, prev = self.search(ia, [ib], True)
        if dist[ib] == float("inf"):
            raise ValueError(f"no walkable path between {a} and {b}")
        out, u = [], ib
        while u != ia:
            out.append(self.cell(u))
            u = prev[u]
        out.append(a)
        out.reverse()
        return out
