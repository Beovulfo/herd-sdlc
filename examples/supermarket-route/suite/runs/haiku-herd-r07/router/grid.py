"""Shortest walking paths on a 4-connected grid.

A grid is given as an adjacency list over flat cell indexes (row * width + col).
Only walkable cells ('.' and 'S') have neighbours; shelves are never entered.
"""
from collections import deque


def distances_from(adj, source, wanted):
    """Walking distance from source to each cell in wanted.

    Returns a dict cell -> distance. A cell that cannot be reached maps to -1.
    The search stops as soon as every wanted cell has been reached.
    """
    dist = [-1] * len(adj)
    dist[source] = 0
    pending = {w for w in wanted if w != source}
    queue = deque([source])
    while queue and pending:
        cur = queue.popleft()
        nxt_dist = dist[cur] + 1
        for nb in adj[cur]:
            if dist[nb] < 0:
                dist[nb] = nxt_dist
                pending.discard(nb)
                queue.append(nb)
    return {w: dist[w] for w in wanted}


def reachable(adj, source):
    """Set of cells reachable from source (source included)."""
    seen = {source}
    queue = deque([source])
    while queue:
        cur = queue.popleft()
        for nb in adj[cur]:
            if nb not in seen:
                seen.add(nb)
                queue.append(nb)
    return seen


def shortest_path(adj, src, dst):
    """Cells of one shortest walk from src to dst.

    The start cell is not included; the end cell is. Returns [] when src == dst.
    """
    if src == dst:
        return []
    parent = {src: None}
    queue = deque([src])
    while queue and dst not in parent:
        cur = queue.popleft()
        for nb in adj[cur]:
            if nb not in parent:
                parent[nb] = cur
                queue.append(nb)
    if dst not in parent:
        raise ValueError("no walk from %d to %d" % (src, dst))
    path = []
    cur = dst
    while cur != src:
        path.append(cur)
        cur = parent[cur]
    path.reverse()
    return path
