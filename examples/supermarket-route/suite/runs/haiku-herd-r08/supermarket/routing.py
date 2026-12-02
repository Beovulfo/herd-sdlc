"""Shortest walks on a Network. One search per start node, cached.

Each search stops as soon as every registered target is found, so a small list on a big
store does not explore the whole store. Targets must be registered before they are asked for.
"""

import heapq


class Router:
    def __init__(self, net, targets):
        self.net = net
        self.targets = set(targets)
        self.targets.add(net.start)
        if net.end is not None:
            self.targets.add(net.end)
        self.cache = {}

    def _search(self, src):
        hit = self.cache.get(src)
        if hit is None:
            need = set(self.targets)
            need.discard(src)
            if self.net.kind == "grid":
                hit = _bfs(self.net.adj, self.net.size, src, need)
            else:
                hit = _dijkstra(self.net.adj, src, need)
            self.cache[src] = hit
        return hit

    def reached(self, node):
        """True when node can be reached from the start (node must be a target)."""
        found, _ = self._search(self.net.start)
        if self.net.kind == "grid":
            return found[node] >= 0
        return node in found

    def dist(self, a, b):
        if a == b:
            return 0.0
        found, _ = self._search(a)
        if self.net.kind == "grid":
            value = found[b]
            if value < 0:
                raise RuntimeError(f"no walk from {a} to {b}: target not registered")
            return float(value)
        value = found.get(b)
        if value is None:
            raise RuntimeError(f"no walk from {a} to {b}: target not registered")
        return value

    def path(self, a, b):
        """The walk from a to b as (node, edge weight) pairs, a excluded, b included."""
        if a == b:
            return []
        _, parent = self._search(a)
        nodes = []
        cur = b
        while cur != a:
            nodes.append(cur)
            cur = parent[cur]
        nodes.reverse()
        steps = []
        prev = a
        for node in nodes:
            steps.append((node, self.net.weight(prev, node)))
            prev = node
        return steps


def _bfs(adj, size, src, need):
    dist = [-1] * size
    parent = [-1] * size
    dist[src] = 0
    queue = [src]
    head = 0
    while head < len(queue) and need:
        u = queue[head]
        head += 1
        du = dist[u] + 1
        for v in adj[u]:
            if dist[v] < 0:
                dist[v] = du
                parent[v] = u
                queue.append(v)
                need.discard(v)
    return dist, parent


def _dijkstra(adj, src, need):
    dist = {src: 0.0}
    parent = {src: None}
    done = set()
    heap = [(0.0, src)]
    while heap and need:
        d, u = heapq.heappop(heap)
        if u in done:
            continue
        done.add(u)
        need.discard(u)
        for v, weight in adj[u]:
            nd = d + weight
            old = dist.get(v)
            if old is None or nd < old:
                dist[v] = nd
                parent[v] = u
                heapq.heappush(heap, (nd, v))
    return dist, parent
