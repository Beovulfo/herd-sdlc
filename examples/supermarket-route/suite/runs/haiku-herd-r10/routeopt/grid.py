"""Walkable grid: cell indexes, 4-neighbour moves, breadth-first search."""

from collections import deque

DIRECTIONS = ((0, -1), (1, 0), (0, 1), (-1, 0))  # north, east, south, west


class Grid:
    """'.' cells are walkable; every other cell is blocked (shelves, walls)."""

    def __init__(self, rows):
        self.width = len(rows[0])
        self.height = len(rows)
        n = self.width * self.height
        self.open = bytearray(n)
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                if ch == ".":
                    self.open[y * self.width + x] = 1
        self.adj = [[] for _ in range(n)]
        for i in range(n):
            if self.open[i]:
                for j in self.neighbours_xy(*self.xy(i)):
                    if self.open[j]:
                        self.adj[i].append(j)

    def index(self, x, y):
        return y * self.width + x

    def xy(self, i):
        return i % self.width, i // self.width

    def in_bounds(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height

    def is_open(self, i):
        return self.open[i] == 1

    def neighbours_xy(self, x, y):
        """Indexes of the in-bounds 4-neighbours of (x, y), walkable or not."""
        out = []
        for dx, dy in DIRECTIONS:
            nx, ny = x + dx, y + dy
            if self.in_bounds(nx, ny):
                out.append(self.index(nx, ny))
        return out

    def search(self, src, targets=None):
        """Breadth-first search from src. Stops early once every target is reached.

        Returns (dist, parent): dist[i] is the walking distance in cells, -1 if not reached.
        """
        n = len(self.adj)
        dist = [-1] * n
        parent = [-1] * n
        dist[src] = 0
        remaining = None
        if targets is not None:
            remaining = set(targets)
            remaining.discard(src)
            if not remaining:
                return dist, parent
        queue = deque([src])
        while queue:
            cur = queue.popleft()
            nd = dist[cur] + 1
            for nb in self.adj[cur]:
                if dist[nb] < 0:
                    dist[nb] = nd
                    parent[nb] = cur
                    if remaining is not None and nb in remaining:
                        remaining.discard(nb)
                        if not remaining:
                            return dist, parent
                    queue.append(nb)
        return dist, parent

    def distances(self, src, targets):
        """Distance in cells from src to each target cell (-1 if unreachable)."""
        dist, _ = self.search(src, targets)
        return {t: dist[t] for t in targets}

    def path(self, parent, src, dst):
        """Cells on the shortest path from src to dst: excludes src, includes dst."""
        out = []
        cur = dst
        while cur != src:
            out.append(cur)
            cur = parent[cur]
            if cur < 0:
                raise ValueError("no path between the two cells")
        out.reverse()
        return out
