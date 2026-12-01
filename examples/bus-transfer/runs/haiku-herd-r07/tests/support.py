"""Shared helpers for the planner tests.

The oracle, the generators and the output checker here share no code with planner.py.
Times are whole minutes on one service day in the model; the JSON files use HH:MM text.
"""

import heapq
import json
import os
import random
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLANNER = os.path.join(ROOT, "planner.py")
SHAPES = ["line", "star", "grid", "loop", "dense", "disconnected", "random"]


# ---------- time text ----------

def hm(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def hm_reading(rng, minutes):
    """One of several ways a person may write the same time."""
    hours, mins = divmod(minutes, 60)
    choice = rng.randrange(3)
    if choice == 0:
        return f"{hours:02d}:{mins:02d}"
    if choice == 1:
        return f"{hours}:{mins:02d}" if hours < 10 else f"{hours:02d}:{mins:02d}"
    return f"{hours:02d}:{mins:02d}:00"


def parse_hm(text):
    """Independent parser for the printed times: HH:MM or HH:MM:SS."""
    parts = text.split(":")
    assert len(parts) in (2, 3), f"bad time {text!r}"
    hours, mins = int(parts[0]), int(parts[1])
    assert 0 <= mins < 60, f"bad minutes in {text!r}"
    if len(parts) == 3:
        assert int(parts[2]) == 0, f"seconds printed for a whole-minute model: {text!r}"
    return hours * 60 + mins


# ---------- generated networks (model: minutes) ----------

def _graph(rng, shape, n):
    """Adjacency lists for the stops 0..n-1 of one network shape."""
    adj = {i: set() for i in range(n)}

    def link(a, b):
        if a != b:
            adj[a].add(b)
            adj[b].add(a)

    if shape == "line":
        for i in range(n - 1):
            link(i, i + 1)
    elif shape == "star":
        for i in range(1, n):
            link(0, i)
    elif shape == "grid":
        width = 3
        for i in range(n):
            if (i + 1) % width and i + 1 < n:
                link(i, i + 1)
            if i + width < n:
                link(i, i + width)
    elif shape == "loop":
        for i in range(n):
            link(i, (i + 1) % n)
    elif shape == "dense":
        for i in range(n):
            for j in range(i + 1, n):
                if rng.random() < 0.7:
                    link(i, j)
    elif shape == "disconnected":
        half = n // 2
        for i in range(n):
            for j in range(i + 1, n):
                if (i < half) == (j < half) and rng.random() < 0.6:
                    link(i, j)
    else:  # random
        for i in range(n):
            for j in range(i + 1, n):
                if rng.random() < 0.25:
                    link(i, j)
    return adj


def _walk(rng, adj, start, length):
    seq = [start]
    for _ in range(length - 1):
        nxt = sorted(adj[seq[-1]])
        if not nxt:
            break
        seq.append(rng.choice(nxt))
    return seq


def _trips(rng, length, count, late=False):
    trips = []
    for _ in range(count):
        t = rng.randrange(300, 1380) if not late else rng.randrange(1380, 1620)
        times = [t]
        for _ in range(length - 1):
            t += rng.randrange(1, 7) + (rng.randrange(0, 2) if rng.random() < 0.3 else 0)
            times.append(t)
        trips.append(times)
    return trips


def gen_model(rng, shape, n_stops=None, n_routes=None, trips_per_route=None, frequency_share=0.0):
    """Return a model: {"stops": [ids], "routes": [{"id", "stops", "trips"} or {"id", "stops", "frequency"}]}."""
    n = n_stops or rng.randrange(4, 11)
    adj = _graph(rng, shape, n)
    nodes = [i for i in range(n) if adj[i]] or [0]
    routes = []
    for r in range(n_routes or rng.randrange(3, 9)):
        start = rng.choice(nodes)
        seq = _walk(rng, adj, start, rng.randrange(2, 8 if shape == "loop" else 6))
        if len(seq) < 2:
            continue
        seq_ids = [f"S{s}" for s in seq]
        rid = f"R{r}"
        if rng.random() < frequency_share:
            first = rng.randrange(300, 1200)
            every = rng.randrange(3, 25)
            offsets = [0]
            for _ in range(len(seq) - 1):
                offsets.append(offsets[-1] + rng.randrange(1, 6))
            last = first + every * rng.randrange(1, 12)
            routes.append({"id": rid, "stops": seq_ids,
                           "frequency": {"first": first, "last": last, "every_min": every,
                                         "offsets_min": offsets}})
        else:
            routes.append({"id": rid, "stops": seq_ids,
                           "trips": _trips(rng, len(seq), trips_per_route or rng.randrange(1, 5),
                                           late=rng.random() < 0.15)})
    return {"stops": [f"S{i}" for i in range(n)], "routes": routes}


def expand(model):
    """Routes with explicit trips in minutes, frequency timetables expanded."""
    out = []
    for r in model["routes"]:
        if "frequency" in r:
            f = r["frequency"]
            trips = []
            start = f["first"]
            while start <= f["last"]:
                trips.append([start + off for off in f["offsets_min"]])
                start += f["every_min"]
            out.append({"id": r["id"], "stops": r["stops"], "trips": trips})
        else:
            out.append({"id": r["id"], "stops": r["stops"], "trips": r["trips"]})
    return out


def to_doc(rng, model, src, dst, depart, readable=False, min_transfer=None):
    """The JSON document the planner reads. readable=True writes times in mixed forms."""
    def t(m):
        return hm_reading(rng, m) if readable else hm(m)

    routes = []
    for r in model["routes"]:
        if "frequency" in r:
            f = r["frequency"]
            routes.append({"id": r["id"], "stops": r["stops"],
                           "frequency": {"first": t(f["first"]), "last": t(f["last"]),
                                         "every_min": f["every_min"],
                                         "offsets_min": f["offsets_min"]}})
        else:
            routes.append({"id": r["id"], "stops": r["stops"],
                           "trips": [[t(x) for x in trip] for trip in r["trips"]]})
    doc = {"stops": list(model["stops"]), "routes": routes,
           "query": {"from": src, "to": dst, "depart": t(depart)}}
    if min_transfer is not None:
        doc["min_transfer_min"] = min_transfer
    return doc


# ---------- oracle: plain Dijkstra over (bus, position) states ----------

def oracle(routes, src, dst, depart, buf=3):
    """Earliest arrival in minutes, or None. Routes: explicit trips in minutes."""
    if src == dst:
        return depart
    trips = []
    through = {}
    for r in routes:
        for times in r["trips"]:
            ti = len(trips)
            trips.append((r["stops"], times))
            for p, s in enumerate(r["stops"]):
                through.setdefault(s, []).append((ti, p))
    heap = []
    seen = set()
    counter = 0

    def push(t, state):
        nonlocal counter
        counter += 1
        heapq.heappush(heap, (t, counter, state))

    push(depart, ("start", src, depart))
    while heap:
        t, _, state = heapq.heappop(heap)
        kind = state[0]
        if kind == "start":
            stop = src
            ready = t
            excluded = None
        elif kind == "alight":
            stop, excluded = state[1], state[3]
            ready = t + buf
        else:  # aboard: at position p of trip ti at time t
            ti, p = state[1], state[2]
            seq, times = trips[ti]
            stop = seq[p]
            if stop == dst:
                return t
            key = ("a", stop, t, ti)
            if key not in seen:
                seen.add(key)
                push(t, ("alight", stop, t, ti))
            if p + 1 < len(seq):
                push(times[p + 1], ("aboard", ti, p + 1))
            continue
        if kind == "alight" and stop == dst:
            return t
        if kind == "start" and stop == dst:
            return t
        for ti, p in through.get(stop, []):
            if ti == excluded:
                continue
            times = trips[ti][1]
            if times[p] >= ready:
                key = ("b", ti, p)
                if key not in seen:
                    seen.add(key)
                    push(times[p], ("aboard", ti, p))
    return None


# ---------- checker for printed output: separate parser and rules ----------

def check_output(text, routes, src, dst, depart, buf=3):
    """Check one printed journey against the timetable. Returns the arrival in minutes.

    Raises AssertionError with the reason when the journey breaks a rule.
    """
    lines = text.strip("\n").split("\n")
    assert lines[0] == f"depart {hm(depart)} from {src}", f"first line: {lines[0]!r}"
    assert lines[-1].startswith(f"arrive {dst} "), f"last line: {lines[-1]!r}"
    arrival = parse_hm(lines[-1].split()[2])
    legs = []
    body = lines[1:-1]
    assert len(body) % 2 == 0, "board and alight lines do not pair up"
    for i in range(0, len(body), 2):
        b, a = body[i].split(), body[i + 1].split()
        assert b[0] == "board" and a[0] == "alight", f"bad pair {body[i]!r} {body[i + 1]!r}"
        assert b[1] == a[1], "board and alight name different buses"
        assert b[2] == "at" and a[2] == "at"
        legs.append((b[1], b[3], parse_hm(b[4]), a[3], parse_hm(a[4])))
    prev_stop, prev_time = src, depart
    for k, (route, bs, bt, as_, at) in enumerate(legs):
        assert bs == prev_stop, f"leg {k} boards at {bs}, but the bus before stopped at {prev_stop}"
        if k == 0:
            assert bt >= depart, f"first board {hm(bt)} before departure"
        else:
            assert bt - prev_time >= buf, f"change at {bs} takes {bt - prev_time} min, need {buf}"
        assert at >= bt, f"leg {k} alights before it boards"
        matched = False
        for r in routes:
            if r["id"] != route:
                continue
            seq = r["stops"]
            for times in r["trips"]:
                for i, s in enumerate(seq):
                    if s != bs or times[i] != bt:
                        continue
                    for j in range(i + 1, len(seq)):
                        if seq[j] == as_ and times[j] == at:
                            matched = True
        assert matched, f"leg {k} ({route} {bs} {hm(bt)} -> {as_} {hm(at)}) is not in the timetable"
        prev_stop, prev_time = as_, at
    assert legs, "a journey must have at least one bus when stops differ"
    assert prev_stop == dst, f"journey ends at {prev_stop}, not {dst}"
    assert prev_time == arrival, "last alight time differs from the arrive line"
    return arrival


# ---------- running the planner ----------

def write_doc(doc):
    folder = tempfile.mkdtemp(prefix="planner-test-")
    path = os.path.join(folder, "network.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(doc, handle)
    return path


def run_cli(path):
    """Run the planner on one file. Returns (exit code, stdout, stderr)."""
    done = subprocess.run([sys.executable, PLANNER, path], capture_output=True, text=True, timeout=120)
    return done.returncode, done.stdout, done.stderr


def run_doc(doc):
    return run_cli(write_doc(doc))
