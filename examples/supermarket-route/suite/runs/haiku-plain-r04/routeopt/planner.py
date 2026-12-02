"""Route planning for the delivery picker.

Problem: visit one access cell per requested product (any cell touching its
fixture), starting at the entrance and ending at the checkout, minimising the
walking distance. This is a Generalised TSP. It is solved in two stages:

1. Pick ORDER: a TSP-path heuristic on the node matrix, where the distance
   between two products is the minimum over their access cells. Nearest
   neighbour construction, then 2-opt and or-opt local search until no
   improving move is left.
2. Access CELLS: for the chosen order, an exact dynamic programme selects the
   access cell of each product that minimises the total walk.

For lists of up to EXHAUSTIVE_MAX_ITEMS items the order is solved exactly by
enumeration. Longer lists use the heuristic above.

The list-order baseline uses the same stage 2 and the same shortest paths. The
only difference is the order, so any saving is due to the ordering alone.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .store import Cell, Product, Store

_EPS = 1e-9


class DistanceOracle:
    """Cached walking distances (metres) between the cells a plan can use.

    One Dijkstra per candidate cell, restricted to the candidate set. Only the
    cells of the requested items are included, so store size does not affect
    the number of searches.
    """

    def __init__(self, store: Store, cells: set[Cell]) -> None:
        self._rows: dict[Cell, dict[Cell, float]] = {}
        for src in cells:
            self._rows[src] = store.distances_from(src, cells)

    def dist(self, a: Cell, b: Cell) -> float:
        if a == b:
            return 0.0
        return self._rows[a].get(b, math.inf)


@dataclass
class Route:
    label: str
    picks: list[Product]          # visiting order
    pick_cells: list[Cell]        # access cell used for each pick
    legs: list[list[Cell]]        # cell paths: entrance->pick1, ..., pickN->checkout
    distance_m: float = 0.0
    planning_time_s: float = 0.0
    extra: dict = field(default_factory=dict)

    @property
    def stops(self) -> list[Cell]:
        return [self.legs[0][0]] + self.pick_cells + [self.legs[-1][-1]]


# ---------------------------------------------------------------- stage 1: order
def _node_matrix(oracle: DistanceOracle, cands: list[list[Cell]]) -> list[list[float]]:
    n = len(cands)
    m = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            best = min(oracle.dist(a, b) for a in cands[i] for b in cands[j])
            m[i][j] = m[j][i] = best
    return m


def _nearest_neighbour(m: list[list[float]]) -> list[int]:
    n = len(m)
    seq = [0]
    remaining = set(range(1, n - 1))
    while remaining:
        cur = seq[-1]
        nxt = min(remaining, key=lambda j: (m[cur][j], j))
        seq.append(nxt)
        remaining.remove(nxt)
    seq.append(n - 1)
    return seq


def _local_search(m: list[list[float]], seq: list[int]) -> list[int]:
    """2-opt and or-opt on an open path whose first and last nodes are fixed."""
    n = len(seq)
    improved = True
    while improved:
        improved = False
        # 2-opt: reverse seq[i..j] when it shortens the path.
        for i in range(1, n - 2):
            for j in range(i + 1, n - 1):
                a, b = seq[i - 1], seq[i]
                c, d = seq[j], seq[j + 1]
                if m[a][c] + m[b][d] < m[a][b] + m[c][d] - _EPS:
                    seq[i:j + 1] = seq[i:j + 1][::-1]
                    improved = True
        # or-opt: move a segment of 1..3 interior nodes elsewhere, maybe reversed.
        for seg_len in (1, 2, 3):
            i = 1
            while i + seg_len <= n - 1:
                seg = seq[i:i + seg_len]
                prev, nxt = seq[i - 1], seq[i + seg_len]
                gain = m[prev][seg[0]] + m[seg[-1]][nxt] - m[prev][nxt]
                rest = seq[:i] + seq[i + seg_len:]
                best_cost, best_pos, best_rev = gain, None, False
                for p in range(len(rest) - 1):
                    x, y = rest[p], rest[p + 1]
                    base = m[x][y]
                    fwd = m[x][seg[0]] + m[seg[-1]][y] - base
                    if fwd < best_cost - _EPS:
                        best_cost, best_pos, best_rev = fwd, p, False
                    rev = m[x][seg[-1]] + m[seg[0]][y] - base
                    if rev < best_cost - _EPS:
                        best_cost, best_pos, best_rev = rev, p, True
                if best_pos is not None:
                    ins = seg[::-1] if best_rev else seg
                    seq[:] = rest[:best_pos + 1] + ins + rest[best_pos + 1:]
                    improved = True
                i += 1
    return seq


def solve_order(m: list[list[float]]) -> list[int]:
    """Node sequence [0, ..., n-1] minimising the open-path length (heuristic)."""
    if len(m) <= 2:
        return list(range(len(m)))
    return _local_search(m, _nearest_neighbour(m))


# ---------------------------------------------------------- stage 2: access cells
def assign_cells(oracle: DistanceOracle, cands: list[list[Cell]], seq: list[int]) -> tuple[list[Cell], float]:
    """Exact choice of one access cell per node, for a fixed node order.

    Returns (cells including start and end, total walk in metres).
    """
    layers = [cands[i] for i in seq]
    best = {layers[0][0]: 0.0}
    back: list[dict[Cell, Cell]] = []
    for layer in layers[1:]:
        new_best: dict[Cell, float] = {}
        bp: dict[Cell, Cell] = {}
        for c in layer:
            prev, cost = min(
                ((p, v + oracle.dist(p, c)) for p, v in best.items()),
                key=lambda t: (t[1], t[0]),
            )
            new_best[c] = cost
            bp[c] = prev
        back.append(bp)
        best = new_best
    end_cell = min(best, key=lambda c: (best[c], c))
    total = best[end_cell]
    cells = [end_cell]
    for bp in reversed(back):
        cells.append(bp[cells[-1]])
    cells.reverse()
    return cells, total


# --------------------------------------------------------------- route building
def _candidates(store: Store, products: list[Product]) -> list[list[Cell]]:
    return (
        [[store.entrance]]
        + [list(store.access_cells(p.id)) for p in products]
        + [[store.checkout]]
    )


def _build_route(
    store: Store,
    products: list[Product],
    order: list[int],
    oracle: DistanceOracle,
    cands: list[list[Cell]],
    label: str,
) -> Route:
    n_nodes = len(products) + 2
    seq = [0] + [i + 1 for i in order] + [n_nodes - 1]
    cells, _ = assign_cells(oracle, cands, seq)
    legs: list[list[Cell]] = []
    total = 0.0
    for a, b in zip(cells, cells[1:]):
        d, path = store.shortest_path(a, b)
        if d == float("inf"):
            raise RuntimeError(f"no walkable path from {a} to {b}")
        legs.append(path)
        total += d
    return Route(
        label=label,
        picks=[products[i] for i in order],
        pick_cells=cells[1:-1],
        legs=legs,
        distance_m=total,
    )


def _exact_refine(
    oracle: DistanceOracle,
    cands: list[list[Cell]],
    seq: list[int],
    cost: float,
    max_passes: int = 4,
) -> tuple[list[int], float]:
    """Local search scored by the exact cell DP (2-opt and single-node moves).

    The matrix search can miss orders whose exact walk is shorter, because the
    matrix uses the best access cell per pair. This pass fixes that. It costs
    about n^2 DP evaluations per pass, so it is capped at max_passes.
    """
    n = len(seq)
    best, best_cost = list(seq), cost
    for _ in range(max_passes):
        improved = False
        for i in range(1, n - 2):
            for j in range(i + 1, n - 1):
                cand = best[:i] + best[i:j + 1][::-1] + best[j + 1:]
                c = assign_cells(oracle, cands, cand)[1]
                if c < best_cost - _EPS:
                    best, best_cost, improved = cand, c, True
        for i in range(1, n - 1):
            node = best[i]
            rest = best[:i] + best[i + 1:]
            for p in range(len(rest) - 1):
                cand = rest[:p + 1] + [node] + rest[p + 1:]
                if cand == best:
                    continue
                c = assign_cells(oracle, cands, cand)[1]
                if c < best_cost - _EPS:
                    best, best_cost, improved = cand, c, True
                    break
        if not improved:
            break
    return best, best_cost


EXHAUSTIVE_MAX_ITEMS = 7  # up to 7! = 5040 orders: exact optimum, cheap enough


def _exhaustive(oracle: DistanceOracle, cands: list[list[Cell]]) -> tuple[list[int], float]:
    import itertools

    n = len(cands)
    best_seq, best_cost = None, math.inf
    for perm in itertools.permutations(range(1, n - 1)):
        seq = [0, *perm, n - 1]
        c = assign_cells(oracle, cands, seq)[1]
        if c < best_cost - _EPS:
            best_seq, best_cost = seq, c
    return best_seq, best_cost


def plan_routes(store: Store, products: list[Product], refine_passes: int = 4) -> tuple[Route, Route]:
    """Return (list_order_route, optimized_route) for the same shopping list."""
    import time

    if not products:
        raise ValueError("no products to plan")
    t0 = time.perf_counter()
    cands = _candidates(store, products)
    all_cells = {c for layer in cands for c in layer}
    oracle = DistanceOracle(store, all_cells)
    m = _node_matrix(oracle, cands)
    # The node matrix uses the best access cell per pair, so its path length is
    # only a lower bound on the exact walk. Candidate orders are therefore
    # re-scored with the exact cell DP, and the list order is always a candidate.
    n = len(m)
    if len(products) <= EXHAUSTIVE_MAX_ITEMS:
        best_seq, best_cost = _exhaustive(oracle, cands)
    else:
        best_seq, best_cost = None, math.inf
        for seq in (solve_order(m), _local_search(m, list(range(n))), list(range(n))):
            _, cost = assign_cells(oracle, cands, seq)
            if cost < best_cost - _EPS:
                best_seq, best_cost = seq, cost
        best_seq, best_cost = _exact_refine(oracle, cands, best_seq, best_cost, max_passes=refine_passes)
    order = [i - 1 for i in best_seq[1:-1]]
    optimized = _build_route(store, products, order, oracle, cands, "optimized")
    t_opt = time.perf_counter() - t0

    baseline = _build_route(store, products, list(range(len(products))), oracle, cands, "list-order")
    optimized.planning_time_s = t_opt
    baseline.planning_time_s = 0.0
    return baseline, optimized
