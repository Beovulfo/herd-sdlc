"""Walking distances and the route optimizer.

Model:
- The picker walks 4-connected floor cells ('.' and 'S'). Shelves ('#') block.
- A product on a floor cell is picked standing on that cell.
- A product on a shelf cell is picked from its pick face: the first walkable
  neighbour, in the order up, left, down, right, that the picker can reach from S.
- Distance between two cells is the length of the shortest walking path (BFS).
- A route starts at S, visits every requested product once, and returns to S.
- The list-order route visits products in the customer's order.
- The optimized route is nearest-neighbour then 2-opt and or-opt local search,
  started from both the list order and the nearest-neighbour tour. The shorter
  result is kept, so it is never longer than the list order.
"""

from array import array
from collections import deque
from dataclasses import dataclass

from .mapio import InputError, WALKABLE_CHARS

FACE_ORDER = ((-1, 0), (0, -1), (1, 0), (0, 1))  # up, left, down, right
EPS = 1e-9


@dataclass(frozen=True)
class Stop:
    pid: str | None   # None for the start/checkout cell
    cell: int         # flat index row * cols + col
    name: str | None = None


class Planner:
    def __init__(self, store):
        self.store = store
        self.rows = store.rows
        self.cols = store.cols
        n = self.rows * self.cols
        self.walk = bytearray(n)
        for r, line in enumerate(store.grid):
            for c, ch in enumerate(line):
                if ch in WALKABLE_CHARS:
                    self.walk[r * self.cols + c] = 1
        self.nbr = [None] * n
        for idx in range(n):
            if self.walk[idx]:
                r, c = divmod(idx, self.cols)
                out = []
                if r > 0 and self.walk[idx - self.cols]:
                    out.append(idx - self.cols)
                if r < self.rows - 1 and self.walk[idx + self.cols]:
                    out.append(idx + self.cols)
                if c > 0 and self.walk[idx - 1]:
                    out.append(idx - 1)
                if c < self.cols - 1 and self.walk[idx + 1]:
                    out.append(idx + 1)
                self.nbr[idx] = out
        self.start = store.start[0] * self.cols + store.start[1]
        self._bfs_cache = {}
        self._dist_start = self.bfs(self.start)

    def index(self, r, c):
        return r * self.cols + c

    def coords(self, idx):
        return divmod(idx, self.cols)

    def bfs(self, src):
        """Walking distance in cells from src to every cell; -1 where unreachable."""
        cached = self._bfs_cache.get(src)
        if cached is not None:
            return cached
        dist = array("i", [-1]) * (self.rows * self.cols)
        dist[src] = 0
        queue = [src]
        i = 0
        nbr = self.nbr
        while i < len(queue):
            u = queue[i]
            i += 1
            du = dist[u] + 1
            for v in nbr[u]:
                if dist[v] < 0:
                    dist[v] = du
                    queue.append(v)
        if len(self._bfs_cache) < 512:
            self._bfs_cache[src] = dist
        return dist

    def pick_cell(self, product):
        """Flat index where the picker stands to take the product, or None if unreachable."""
        r, c = product.row, product.col
        idx = self.index(r, c)
        if self.walk[idx]:
            candidates = [idx]
        else:
            candidates = []
            for dr, dc in FACE_ORDER:
                rr, cc = r + dr, c + dc
                if 0 <= rr < self.rows and 0 <= cc < self.cols:
                    face = self.index(rr, cc)
                    if self.walk[face]:
                        candidates.append(face)
        for cell in candidates:
            if self._dist_start[cell] >= 0:
                return cell
        return None

    def stops_for(self, products):
        """Stops for the requested products, with the start stop at index 0 of the result list."""
        stops = []
        for product in products:
            cell = self.pick_cell(product)
            if cell is None:
                raise InputError(
                    f"product '{product.pid}' ({product.name}) cannot be reached from the start"
                )
            stops.append(Stop(product.pid, cell, product.name))
        return stops

    def distance_matrix(self, stops):
        """Walking distances between all stops (start included at index 0)."""
        n = len(stops)
        matrix = [None] * n
        for i in range(n):
            row = self.bfs(stops[i].cell)
            matrix[i] = [row[stops[j].cell] for j in range(n)]
        return matrix

    def path(self, src, dst):
        """Cells entered when walking from cell src to cell dst (excluding src, including dst)."""
        if src == dst:
            return []
        dist = self.bfs(src)
        if dist[dst] < 0:
            raise InputError("internal: no walking path between stops")
        out = []
        cur = dst
        while cur != src:
            out.append(cur)
            want = dist[cur] - 1
            for w in self.nbr[cur]:
                if dist[w] == want:
                    cur = w
                    break
        out.reverse()
        return out

    def optimize(self, stops, matrix):
        """Best visiting order of stops 1..n (indices into stops), start at 0. Returns list of indices."""
        n = len(stops) - 1
        listed = list(range(1, n + 1))
        candidates = [self._local_search(matrix, listed)]
        nn = self._nearest_neighbour(matrix)
        candidates.append(self._local_search(matrix, nn))
        return min(candidates, key=lambda order: tour_cost(matrix, order))

    @staticmethod
    def _nearest_neighbour(matrix):
        n = len(matrix) - 1
        left = set(range(1, n + 1))
        order = []
        cur = 0
        while left:
            nxt = min(left, key=lambda j: (matrix[cur][j], j))
            order.append(nxt)
            left.remove(nxt)
            cur = nxt
        return order

    @staticmethod
    def _local_search(matrix, order):
        tour = [0] + list(order) + [0]
        n = len(tour) - 2
        improved = True
        while improved:
            improved = False
            # 2-opt: reverse tour[i..j]
            for i in range(1, n):
                for j in range(i + 1, n + 1):
                    a, b, c, d = tour[i - 1], tour[i], tour[j], tour[j + 1]
                    delta = matrix[a][c] + matrix[b][d] - matrix[a][b] - matrix[c][d]
                    if delta < -EPS:
                        tour[i:j + 1] = tour[i:j + 1][::-1]
                        improved = True
            # or-opt: move a segment of 1..3 stops elsewhere
            for seg in (1, 2, 3):
                i = 1
                while i + seg <= n + 1:
                    segment = tour[i:i + seg]
                    prev, nxt = tour[i - 1], tour[i + seg]
                    remaining = tour[:i] + tour[i + seg:]
                    remove_gain = matrix[prev][segment[0]] + matrix[segment[-1]][nxt] - matrix[prev][nxt]
                    best_k, best_delta = None, -EPS
                    for k in range(1, len(remaining)):
                        x, y = remaining[k - 1], remaining[k]
                        add = matrix[x][segment[0]] + matrix[segment[-1]][y] - matrix[x][y]
                        delta = add - remove_gain
                        if delta < best_delta:
                            best_k, best_delta = k, delta
                    if best_k is not None:
                        tour = remaining[:best_k] + segment + remaining[best_k:]
                        improved = True
                    i += 1
        return tour[1:-1]


def tour_cost(matrix, order):
    seq = [0] + list(order) + [0]
    return sum(matrix[seq[k]][seq[k + 1]] for k in range(len(seq) - 1))


def plan_routes(store, products):
    """Return (stops_list_order, stops_optimized): each is [start, p1, ..., pn, start] as Stop lists."""
    planner = Planner(store)
    start_stop = Stop(None, planner.start)
    stops = [start_stop] + planner.stops_for(products)
    matrix = planner.distance_matrix(stops)
    listed_route = [start_stop] + stops[1:] + [start_stop]
    best = planner.optimize(stops, matrix)
    optimized_route = [start_stop] + [stops[i] for i in best] + [start_stop]
    return planner, listed_route, optimized_route
