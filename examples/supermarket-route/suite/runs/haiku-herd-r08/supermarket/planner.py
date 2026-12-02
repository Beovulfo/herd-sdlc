"""Pickup order and pickup spot for each product.

The objective is walking distance from S through every product to E. Picking time is
the same whatever the order (one pick per product), so the shortest walk is also the
fastest basket. Walking time is distance / walk speed for every edge.

  * up to EXACT_LIMIT products: exact (Held-Karp over subsets, with the pickup spot
    as part of the state, so a shelf product can be picked from any neighbour);
  * more products: nearest neighbour + 2-opt on the product-to-product distances,
    then the best pickup spots for that order. The list order is kept if it is shorter.
"""

from dataclasses import dataclass

EXACT_LIMIT = 12
EPS = 1e-9


@dataclass(frozen=True)
class Stop:
    product: object
    access: tuple  # reachable node indices where the picker can stand


def best_accesses(stops, net, router):
    """Cost and pickup spots of visiting stops in the given order, from S to E."""
    start = net.start
    end = net.end if net.end is not None else start
    layers = []
    cur = {start: (0.0, None)}
    for stop in stops:
        nxt = {}
        for a in stop.access:
            best_cost, best_prev = None, None
            for p, (cost, _) in cur.items():
                value = cost + router.dist(p, a)
                if best_cost is None or value < best_cost:
                    best_cost, best_prev = value, p
            nxt[a] = (best_cost, best_prev)
        layers.append(nxt)
        cur = nxt
    end_cost, end_node = None, None
    for p, (cost, _) in cur.items():
        value = cost + router.dist(p, end)
        if end_cost is None or value < end_cost:
            end_cost, end_node = value, p
    chosen = [None] * len(stops)
    node = end_node
    for k in range(len(stops) - 1, -1, -1):
        chosen[k] = node
        node = layers[k][node][1]
    return end_cost, chosen


def _exact(stops, net, router):
    n = len(stops)
    start = net.start
    end = net.end if net.end is not None else start
    full = (1 << n) - 1
    states = {}
    for j, stop in enumerate(stops):
        layer = states.setdefault(1 << j, {})
        for a in stop.access:
            layer[(j, a)] = (router.dist(start, a), None)
    for mask in range(1, full + 1):
        layer = states.get(mask)
        if not layer:
            continue
        for (j, a), (cost, _) in layer.items():
            for k in range(n):
                bit = 1 << k
                if mask & bit:
                    continue
                nxt = states.setdefault(mask | bit, {})
                for b in stops[k].access:
                    value = cost + router.dist(a, b)
                    old = nxt.get((k, b))
                    if old is None or value < old[0]:
                        nxt[(k, b)] = (value, (j, a))
    best_cost, best_key = None, None
    for key, (cost, _) in states[full].items():
        value = cost + router.dist(key[1], end)
        if best_cost is None or value < best_cost:
            best_cost, best_key = value, key
    order = []
    mask = full
    key = best_key
    while key is not None:
        j, a = key
        order.append((j, a))
        _, prev = states[mask][key]
        mask ^= 1 << j
        key = prev
    order.reverse()
    return best_cost, [stops[j] for j, _ in order], [a for _, a in order]


def _heuristic_sequence(stops, net, router):
    n = len(stops)
    start = net.start
    end = net.end if net.end is not None else start
    groups = [(start,)] + [stop.access for stop in stops] + [(end,)]
    m = len(groups)
    cost = [[0.0] * m for _ in range(m)]
    for i in range(m):
        for j in range(i + 1, m):
            value = min(router.dist(x, y) for x in groups[i] for y in groups[j])
            cost[i][j] = cost[j][i] = value
    route = [0]
    left = set(range(1, n + 1))
    while left:
        here = route[-1]
        nxt = min(left, key=lambda k: (cost[here][k], k))
        route.append(nxt)
        left.remove(nxt)
    route.append(n + 1)
    improved = True
    passes = 0
    while improved and passes < 200:
        improved = False
        passes += 1
        for i in range(1, n + 1):
            for j in range(i + 1, n + 1):
                gain = (
                    cost[route[i - 1]][route[i]]
                    + cost[route[j]][route[j + 1]]
                    - cost[route[i - 1]][route[j]]
                    - cost[route[i]][route[j + 1]]
                )
                if gain > EPS:
                    route[i:j + 1] = route[i:j + 1][::-1]
                    improved = True
    return [stops[k - 1] for k in route[1:-1]]


def optimize(stops, net, router):
    """Return (distance, stops in visiting order, pickup spot for each stop)."""
    base_cost, base_spots = best_accesses(stops, net, router)
    if len(stops) <= EXACT_LIMIT:
        cost, order, spots = _exact(stops, net, router)
    else:
        order = _heuristic_sequence(stops, net, router)
        cost, spots = best_accesses(order, net, router)
    if base_cost + EPS < cost:
        return base_cost, list(stops), base_spots
    return cost, order, spots
