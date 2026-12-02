"""The store grid and walking distances (breadth-first search, 4-neighbour steps)."""

from __future__ import annotations

from array import array

from .model import WALL


class Grid:
    def __init__(self, rows: tuple):
        self.w = len(rows[0])
        self.h = len(rows)
        self.n = self.w * self.h
        self.chars = "".join(rows)
        self._open = bytes(0 if ch == WALL else 1 for ch in self.chars)
        self._fields: dict[int, array] = {}

    def index(self, row: int, col: int) -> int:
        return row * self.w + col

    def rc(self, cell: int) -> tuple[int, int]:
        return divmod(cell, self.w)

    def candidates(self, row: int, col: int) -> list[int]:
        """Cells a person can pick a product from: the cell itself if it is floor,
        otherwise the floor cells 4-adjacent to it."""
        w, h = self.w, self.h
        if self.chars[row * w + col] != WALL:
            return [row * w + col]
        out = []
        for r, c in ((row - 1, col), (row + 1, col), (row, col - 1), (row, col + 1)):
            if 0 <= r < h and 0 <= c < w and self.chars[r * w + c] != WALL:
                out.append(r * w + c)
        return out

    def field(self, source: int) -> array:
        """Shortest walking distance from source to every cell (-1 when unreachable)."""
        found = self._fields.get(source)
        if found is None:
            found = self._fields[source] = self._bfs(source)
        return found

    def _bfs(self, source: int) -> array:
        w, n, opened = self.w, self.n, self._open
        dist = array("i", [-1]) * n
        dist[source] = 0
        queue = [source]
        for cell in queue:
            step = dist[cell] + 1
            col = cell % w
            nbrs = []
            if cell >= w:
                nbrs.append(cell - w)
            if cell + w < n:
                nbrs.append(cell + w)
            if col:
                nbrs.append(cell - 1)
            if col < w - 1:
                nbrs.append(cell + 1)
            for nb in nbrs:
                if opened[nb] and dist[nb] < 0:
                    dist[nb] = step
                    queue.append(nb)
        return dist
