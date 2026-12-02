"""The walkable network of a scenario: grid cells or graph nodes.

A grid cell is walkable unless it is '#'. Moves go up, down, left or right at cost 1.
A product on a walkable cell (or a graph node) is picked standing on it. A product on a
shelf ('#') is picked standing on any walkable orthogonal neighbour.
"""

from .scenario import ScenarioError


class Network:
    def __init__(self, scenario):
        self.kind = scenario.kind
        if self.kind == "grid":
            self._build_grid(scenario.rows)
        else:
            self._build_graph(scenario.edges)

    def _build_grid(self, rows):
        h, w = len(rows), len(rows[0])
        self.height, self.width = h, w
        self.size = h * w
        walk = bytearray(self.size)
        self.start = self.end = None
        for r, row in enumerate(rows):
            for c, ch in enumerate(row):
                i = r * w + c
                if ch != "#":
                    walk[i] = 1
                if ch == "S":
                    self.start = i
                elif ch == "E":
                    self.end = i
        adj = [()] * self.size
        for i in range(self.size):
            if not walk[i]:
                continue
            r, c = divmod(i, w)
            near = []
            if r > 0 and walk[i - w]:
                near.append(i - w)
            if r < h - 1 and walk[i + w]:
                near.append(i + w)
            if c > 0 and walk[i - 1]:
                near.append(i - 1)
            if c < w - 1 and walk[i + 1]:
                near.append(i + 1)
            adj[i] = near
        self.walk = walk
        self.adj = adj

    def _build_graph(self, edges):
        self.names = []
        self.index = {}
        for a, b, _ in edges:
            for x in (a, b):
                if x not in self.index:
                    self.index[x] = len(self.names)
                    self.names.append(x)
        self.size = len(self.names)
        self.adj = [[] for _ in range(self.size)]
        self.wmap = {}
        for a, b, weight in edges:
            ia, ib = self.index[a], self.index[b]
            self.adj[ia].append((ib, weight))
            self.adj[ib].append((ia, weight))
            for key in ((ia, ib), (ib, ia)):
                if key not in self.wmap or weight < self.wmap[key]:
                    self.wmap[key] = weight
        self.start = self.index["S"]
        self.end = self.index.get("E")
        self.walk = None

    def access_of(self, product):
        """Node indices where the picker can stand to pick this product (may be empty)."""
        if self.kind == "graph":
            return [self.index[product.where]]
        r, c = product.where
        h, w = self.height, self.width
        if not (0 <= r < h and 0 <= c < w):
            raise ScenarioError(
                f"product {product.pid} at {r},{c} is outside the GRID ({h} rows, {w} columns)"
            )
        i = r * w + c
        if self.walk[i]:
            return [i]
        near = []
        if r > 0 and self.walk[i - w]:
            near.append(i - w)
        if r < h - 1 and self.walk[i + w]:
            near.append(i + w)
        if c > 0 and self.walk[i - 1]:
            near.append(i - 1)
        if c < w - 1 and self.walk[i + 1]:
            near.append(i + 1)
        return near

    def label(self, i):
        if self.kind == "graph":
            return self.names[i]
        return f"{i // self.width},{i % self.width}"

    def weight(self, a, b):
        if self.kind == "graph":
            return self.wmap[(a, b)]
        return 1.0
