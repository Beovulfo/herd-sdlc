"""Breadth-first search over the walkable cells: every move is one cell, up, down, left or right."""

from __future__ import annotations

from collections import deque


def bfs(store, src: int, want=None):
    """Return (dist, parent) lists over all cells.

    dist[cell] is the number of steps from src, or -1 if unreachable.
    The search stops early once every cell in `want` has been reached.
    """
    rows, cols, walk = store.rows, store.cols, store.walk
    size = rows * cols
    dist = [-1] * size
    parent = [-1] * size
    dist[src] = 0
    pending = None
    if want is not None:
        pending = set(want)
        pending.discard(src)
        if not pending:
            return dist, parent
    queue = deque([src])
    while queue:
        cur = queue.popleft()
        nd = dist[cur] + 1
        row, col = divmod(cur, cols)
        cand = []
        if row > 0:
            cand.append(cur - cols)
        if row < rows - 1:
            cand.append(cur + cols)
        if col > 0:
            cand.append(cur - 1)
        if col < cols - 1:
            cand.append(cur + 1)
        for nb in cand:
            if walk[nb] and dist[nb] < 0:
                dist[nb] = nd
                parent[nb] = cur
                queue.append(nb)
                if pending is not None:
                    pending.discard(nb)
        if pending is not None and not pending:
            break
    return dist, parent


def walk_path(parent, src: int, dst: int) -> list:
    """Cells after src up to and including dst, along the BFS tree."""
    cells = []
    cur = dst
    while cur != src:
        cells.append(cur)
        cur = parent[cur]
    cells.reverse()
    return cells
