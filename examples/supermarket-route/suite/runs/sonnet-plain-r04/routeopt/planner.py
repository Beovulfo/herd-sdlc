"""Builds distance data for a shopping list and plans routes over it."""
from __future__ import annotations
from dataclasses import dataclass
from .pathing import Grid
from .store import StoreError
from . import tsp


class RoutingContext:
    """Shortest-path distances (in cells) between every possible pick cell of
    every product, plus start and end. Computed once, shared by all strategies."""

    def __init__(self, store, products):
        self.store, self.products = store, list(products)
        self.grid = Grid(store)
        g = self.grid
        cell_idx: dict[tuple, int] = {}
        self.cells: list[tuple] = []

        def node(c):
            if c not in cell_idx:
                cell_idx[c] = len(self.cells)
                self.cells.append(c)
            return cell_idx[c]

        self.start_node, self.end_node = node(store.start), node(store.end)
        self.cands = [[node(c) for c in store.access_cells(p)] for p in self.products]
        m = len(self.cells)
        self.M = [[0.0] * m for _ in range(m)]
        gi = [g.idx(c) for c in self.cells]
        for i in range(m - 1):
            dist, _ = g.search(gi[i], gi[i + 1:])
            for j in range(i + 1, m):
                d = dist[gi[j]]
                self.M[i][j] = self.M[j][i] = d
        inf = float("inf")
        for p, cs in zip(self.products, self.cands):
            if all(self.M[self.start_node][c] == inf for c in cs):
                raise StoreError(f"product {p.id} ({p.name}) is unreachable from the entrance")
        if self.M[self.start_node][self.end_node] == inf:
            raise StoreError("checkout is unreachable from the entrance")
        # product-level matrix (best access cell pair); node 0=start, n+1=end
        n = len(self.products)
        groups = [[self.start_node]] + self.cands + [[self.end_node]]
        self.D = [[min(self.M[a][b] for a in ga for b in gb) if ga is not gb else 0.0
                   for gb in groups] for ga in groups]
        self.n = n

    def best_access(self, order):
        """Pick the access cell of each stop (layered DP) minimising total
        distance for a fixed visiting order. Returns (node list, cost in cells)."""
        layers = [[self.start_node]] + [self.cands[i] for i in order] + [[self.end_node]]
        cost = {self.start_node: 0.0}
        back = []
        for layer in layers[1:]:
            ncost, nb = {}, {}
            for b in layer:
                a = min(cost, key=lambda a: cost[a] + self.M[a][b])
                ncost[b], nb[b] = cost[a] + self.M[a][b], a
            cost = ncost
            back.append(nb)
        node = self.end_node
        seq = [node]
        for nb in reversed(back):
            node = nb[node]
            seq.append(node)
        seq.reverse()
        return seq[1:-1], cost[self.end_node]


@dataclass
class Plan:
    strategy: str
    order: list            # product ids in visiting order
    pick_cells: list       # (x, y) cell where each product is picked
    path: list             # every cell walked, entrance -> checkout
    pick_at: list          # index into path at which each pick happens
    length_cells: float    # path length in cells (diagonal = sqrt 2)


def plan_route(ctx: RoutingContext, strategy="optimized", time_limit=1.0, seed=0) -> Plan:
    """strategy 'list'      : visit in the customer's list order (baseline).
       strategy 'optimized' : TSP-optimised order.
       Both choose the best shelf-side access cell for their order."""
    n = ctx.n
    if strategy == "list":
        order = list(range(n))
    elif strategy == "optimized":
        tour = tsp.solve(ctx.D, n, time_limit, seed)
        order = [t - 1 for t in tour[1:-1]]
    else:
        raise ValueError(strategy)
    nodes, _ = ctx.best_access(order)
    seq = [ctx.start_node] + nodes + [ctx.end_node]
    path, pick_at = [ctx.cells[seq[0]]], []
    for k in range(1, len(seq)):
        seg = ctx.grid.path(ctx.cells[seq[k - 1]], ctx.cells[seq[k]])
        path.extend(seg[1:])
        if k <= n:
            pick_at.append(len(path) - 1)
    length = sum(1.0 if a[0] == b[0] or a[1] == b[1] else 2 ** 0.5 for a, b in zip(path, path[1:]))
    return Plan(strategy, [ctx.products[i].id for i in order],
                [ctx.cells[x] for x in nodes], path, pick_at, length)
