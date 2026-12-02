"""Route planning: exact subset DP up to EXACT_LIMIT items, heuristic above."""
from .store import RouteError

EXACT_LIMIT = 12
PICK_SECONDS = 3
INF = float("inf")
EPS = 1e-9


class Route:
    def __init__(self, stops, distance):
        self.stops = stops        # list of (pid, cell), in visiting order
        self.distance = distance  # cells moved, start S to end E


def check_servable(store, ids, D):
    """Candidate pick cells per requested product, or a RouteError naming the problem."""
    from_start = D.row(store.start)
    if from_start[store.end] < 0:
        raise RouteError("checkout E cannot be reached from entrance S")
    cands = []
    for pid in ids:
        cs = [c for c in store.pick_cells(pid) if from_start[c] >= 0]
        if not cs:
            p = store.products[pid]
            raise RouteError(
                f"requested product {pid} ({p.name}) cannot be reached from entrance S")
        cands.append(cs)
    return cands


def _seq_distance(D, cells):
    return sum(D(cells[i], cells[i + 1]) for i in range(len(cells) - 1))


def _exact(store, cand, D):
    """Held-Karp over (set of products done, cell of the last pick)."""
    k = len(cand)
    nodes = [(j, c) for j in range(k) for c in cand[j]]
    m = len(nodes)
    size = 1 << k
    best = [[INF] * m for _ in range(size)]
    par = [[-1] * m for _ in range(size)]
    for ni, (j, c) in enumerate(nodes):
        best[1 << j][ni] = D(store.start, c)
    for mask in range(1, size):
        row = best[mask]
        for ni in range(m):
            cost = row[ni]
            if cost == INF:
                continue
            drow = D.row(nodes[ni][1])
            for nj in range(m):
                q, cq = nodes[nj]
                bit = 1 << q
                if mask & bit:
                    continue
                nm = mask | bit
                v = cost + drow[cq]
                if v < best[nm][nj]:
                    best[nm][nj] = v
                    par[nm][nj] = ni
    full = size - 1
    last = None
    for ni, (j, c) in enumerate(nodes):
        if best[full][ni] == INF:
            continue
        tot = best[full][ni] + D(c, store.end)
        if last is None or tot < last[0]:
            last = (tot, ni)
    order = []
    mask = full
    ni = last[1]
    while ni != -1:
        j, c = nodes[ni]
        order.append((j, c))
        prev = par[mask][ni]
        mask ^= 1 << j
        ni = prev
    order.reverse()
    return order


def _heuristic(store, cand, D):
    """Nearest neighbour, then 2-opt and cell re-choice until no gain."""
    k = len(cand)
    cur = store.start
    left = set(range(k))
    stops = []
    while left:
        bestv = None
        for j in sorted(left):
            for c in cand[j]:
                d = D(cur, c)
                if bestv is None or d < bestv[0]:
                    bestv = (d, j, c)
        _, j, c = bestv
        stops.append([j, c])
        left.discard(j)
        cur = c

    def seq_of(st):
        return [store.start] + [c for _, c in st] + [store.end]

    n = len(stops)
    improved = True
    passes = 0
    while improved and passes < 100:
        improved = False
        passes += 1
        seq = seq_of(stops)
        for i in range(n):
            for j in range(i + 1, n):
                a, b, c_, d_ = seq[i], seq[i + 1], seq[j + 1], seq[j + 2]
                if D(a, c_) + D(b, d_) < D(a, b) + D(c_, d_) - EPS:
                    stops[i:j + 1] = stops[i:j + 1][::-1]
                    seq = seq_of(stops)
                    improved = True
        seq = seq_of(stops)
        for s in range(n):
            j, c = stops[s]
            prev, nxt = seq[s], seq[s + 2]
            cost_now = D(prev, c) + D(c, nxt)
            for c2 in cand[j]:
                if c2 == c:
                    continue
                if D(prev, c2) + D(c2, nxt) < cost_now - EPS:
                    stops[s] = [j, c2]
                    c = c2
                    cost_now = D(prev, c) + D(c, nxt)
                    improved = True
            seq = seq_of(stops)
    return [(j, c) for j, c in stops]


def plan_optimized(store, ids, D):
    cand = check_servable(store, ids, D)
    if len(ids) <= EXACT_LIMIT:
        order = _exact(store, cand, D)
    else:
        order = _heuristic(store, cand, D)
    stops = [(ids[j], c) for j, c in order]
    cells = [store.start] + [c for _, c in stops] + [store.end]
    return Route(stops, _seq_distance(D, cells))


def plan_baseline(store, ids, D):
    """List order: each product in the order requested, nearest pick cell each time."""
    cand = check_servable(store, ids, D)
    cur = store.start
    stops = []
    for pid, cs in zip(ids, cand):
        c = min(cs, key=lambda x: D(cur, x))
        stops.append((pid, c))
        cur = c
    cells = [store.start] + [c for _, c in stops] + [store.end]
    return Route(stops, _seq_distance(D, cells))
