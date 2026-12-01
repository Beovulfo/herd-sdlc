"""Shared helpers for the tests: a random network generator, an independent
reference answer (does not use planner.py), and a checker for printed journeys."""
import os
import random
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import planner  # noqa: E402

PLANNER = os.path.join(ROOT, "planner.py")


def fmt(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def make_model(rng, n_stops=6, n_routes=3, max_len=4, trips_per_route=2,
               conn_prob=0.3, max_dwell=0, day_span=600, max_run=15):
    """Random timetable. Returns (stops, routes, trips).
    routes: {route id: [stop ids]}.
    trips: list of (trip id, route id or None, stop ids, arr, dep).
    Trips with route None are written as conn legs and may have dwell times."""
    stops = [f"S{i}" for i in range(n_stops)]
    routes = {}
    for r in range(n_routes):
        length = rng.randint(2, max_len)
        routes[f"R{r}"] = [rng.choice(stops) for _ in range(length)]
    trips = []
    for rid, seq in routes.items():
        for k in range(trips_per_route):
            conn = rng.random() < conn_prob
            t = rng.randint(0, day_span)
            arr, dep = [], []
            for i in range(len(seq)):
                if i > 0:
                    t += rng.randint(0, max_run)
                a = t
                w = rng.randint(0, max_dwell) if (conn and 0 < i < len(seq) - 1) else 0
                arr.append(a)
                dep.append(a + w)
                t = a + w
            trips.append((f"{rid}t{k}", None if conn else rid, list(seq), arr, dep))
    return stops, routes, trips


def render(stops, routes, trips, query):
    """Feed text for a model. query = (from, to, depart minutes)."""
    lines = [f"stop {s} Name {s}" for s in stops]
    used = {rid for _, rid, _, _, _ in trips}
    for rid, seq in routes.items():
        if rid in used:
            lines.append(f"route {rid} " + " ".join(seq))
    for tid, rid, seq, arr, dep in trips:
        if rid is not None:
            lines.append(f"trip {tid} {rid} " + " ".join(fmt(a) for a in arr))
        else:
            for i in range(len(seq) - 1):
                lines.append(f"conn {tid} {seq[i]} {fmt(dep[i])} {seq[i + 1]} {fmt(arr[i + 1])}")
    a, b, d = query
    lines.append(f"query {a} {b} {fmt(d)}")
    return "\n".join(lines) + "\n"


def reference(trips, src, dst, depart, min_change):
    """Earliest arrival at dst, or None. Bellman-Ford style fixed point over
    'ready' times: a stop reached at time a can be left by a bus leaving at or
    after a + min_change, except the start stop, which is left at depart."""
    if src == dst:
        return depart
    ready = {src: depart}
    changed = True
    while changed:
        changed = False
        for _, _, seq, arr, dep in trips:
            for j in range(len(seq) - 1):
                if seq[j] in ready and ready[seq[j]] <= dep[j]:
                    for k in range(j + 1, len(seq)):
                        cand = arr[k] + min_change
                        if seq[k] not in ready or cand < ready[seq[k]]:
                            ready[seq[k]] = cand
                            changed = True
    best = None
    for _, _, seq, arr, dep in trips:
        for j in range(len(seq) - 1):
            if seq[j] in ready and ready[seq[j]] <= dep[j]:
                for k in range(j + 1, len(seq)):
                    if seq[k] == dst and (best is None or arr[k] < best):
                        best = arr[k]
    return best


def random_query(rng, stops, depart_max=600):
    a, b = rng.sample(stops, 2)
    return a, b, rng.randint(0, depart_max)


def check_journey(legs_text, trips, src, dst, depart, min_change, arrival):
    """Separate checker for a printed journey (list of 'ride ...' lines plus the
    arrive value). Returns None when valid, else a message."""
    by_id = {tid: (seq, arr, dep) for tid, _, seq, arr, dep in trips}
    rides = []
    for line in legs_text:
        p = line.split()
        if p[0] != "ride" or len(p) != 6:
            return f"bad ride line {line!r}"
        rides.append((p[1], p[2], tm(p[3]), p[4], tm(p[5])))
    if not rides:
        return "no ride" if src != dst else None
    if rides[0][1] != src or rides[-1][3] != dst:
        return "journey does not start and end at the query stops"
    prev_arr = None
    for k, (tid, a, d, b, arr_t) in enumerate(rides):
        if tid not in by_id:
            return f"unknown trip {tid}"
        seq, arr, dep = by_id[tid]
        ok = False
        for j in range(len(seq) - 1):
            for q in range(j + 1, len(seq)):
                if seq[j] == a and dep[j] == d and seq[q] == b and arr[q] == arr_t:
                    ok = True
        if not ok:
            return f"ride {tid} {a} {fmt(d)} {b} {fmt(arr_t)} is not on that trip"
        if k == 0:
            if d < depart:
                return "first bus leaves before the departure time"
        else:
            if rides[k - 1][3] != a:
                return "rides do not connect"
            if d < prev_arr + min_change:
                return "change time too short"
        prev_arr = arr_t
    if arrival != rides[-1][4]:
        return "arrive time does not match last ride"
    return None


def tm(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def run_cli(path, *extra):
    return subprocess.run([sys.executable, PLANNER, path, *extra],
                          capture_output=True, text=True)


def write_tmp(text, name="feed.txt"):
    d = tempfile.mkdtemp(prefix="planner-test-")
    p = os.path.join(d, name)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)
    return p


def rng_for(seed):
    return random.Random(seed)
