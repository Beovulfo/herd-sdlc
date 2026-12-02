"""Grid with walkable cells stored as flat indices. Breadth-first search gives shortest walks
(every step costs 1), so the cost of a walk is its number of moves."""
from collections import deque

INF = float("inf")


class Grid:
    def __init__(self, rows):
        self.n_rows = len(rows)
        self.n_cols = len(rows[0])
        self.walk = bytearray(self.n_rows * self.n_cols)
        for r, line in enumerate(rows):
            base = r * self.n_cols
            for c, ch in enumerate(line):
                if ch == ".":
                    self.walk[base + c] = 1

    def index(self, cell):
        return cell[0] * self.n_cols + cell[1]

    def cell(self, i):
        return divmod(i, self.n_cols)

    def adjacent(self, i):
        """All four neighbours inside the grid, walkable or not."""
        r, c = divmod(i, self.n_cols)
        if r > 0:
            yield i - self.n_cols
        if r < self.n_rows - 1:
            yield i + self.n_cols
        if c > 0:
            yield i - 1
        if c < self.n_cols - 1:
            yield i + 1

    def neighbours(self, i):
        walk = self.walk
        for j in self.adjacent(i):
            if walk[j]:
                yield j

    def access_cells(self, i):
        """Walkable cells a picker can stand on to take the product at cell i."""
        if self.walk[i]:
            return [i]
        return sorted(j for j in self.adjacent(i) if self.walk[j])

    def distances_from(self, src):
        """Distance from src to every cell; -1 where unreachable."""
        dist = [-1] * (self.n_rows * self.n_cols)
        dist[src] = 0
        queue = deque([src])
        while queue:
            i = queue.popleft()
            d = dist[i] + 1
            for j in self.neighbours(i):
                if dist[j] < 0:
                    dist[j] = d
                    queue.append(j)
        return dist

    def distances_to(self, src, targets):
        """Distances from src to the given targets only; stops once all are settled.
        Unreached targets are absent from the result."""
        remaining = set(targets)
        found = {}
        if src in remaining:
            remaining.discard(src)
            found[src] = 0
        if not remaining:
            return found
        dist = [-1] * (self.n_rows * self.n_cols)
        dist[src] = 0
        queue = deque([src])
        while queue and remaining:
            i = queue.popleft()
            d = dist[i] + 1
            for j in self.neighbours(i):
                if dist[j] < 0:
                    dist[j] = d
                    queue.append(j)
                    if j in remaining:
                        remaining.discard(j)
                        found[j] = d
        return found

    def path(self, src, dst):
        """One shortest walk from src to dst as a list of cells (indices), both ends included."""
        if src == dst:
            return [src]
        parent = [-1] * (self.n_rows * self.n_cols)
        parent[src] = src
        queue = deque([src])
        while queue and parent[dst] < 0:
            i = queue.popleft()
            for j in self.neighbours(i):
                if parent[j] < 0:
                    parent[j] = i
                    queue.append(j)
        if parent[dst] < 0:
            return None
        walk = [dst]
        while walk[-1] != src:
            walk.append(parent[walk[-1]])
        walk.reverse()
        return walk
