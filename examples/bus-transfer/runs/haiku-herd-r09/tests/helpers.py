"""Shared test helpers: plain network data, an independent brute-force search,
random network generators and a checker for printed journeys."""

import contextlib
import io
import os
import random
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLANNER = os.path.join(ROOT, "planner.py")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import planner  # noqa: E402  (the code under test)


class Net:
    """Plain network data, independent of the planner's own parser.

    stops:  list of stop ids
    routes: dict route id -> list of stop ids in order
    trips:  list of (route id, [minute times, one per stop of the route])
    """

    def __init__(self, stops, routes, trips):
        self.stops = list(stops)
        self.routes = {rid: list(st) for rid, st in routes.items()}
        self.trips = [(rid, list(times)) for rid, times in trips]


def fmt(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def hm(text):
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def net_text(net):
    lines = [f"stop {s}" for s in net.stops]
    lines += [f"route {rid} {' '.join(st)}" for rid, st in net.routes.items()]
    lines += [f"trip {rid} {' '.join(fmt(t) for t in times)}" for rid, times in net.trips]
    return "\n".join(lines) + "\n"


def brute_earliest(net, origin, dest, depart, min_change):
    """Earliest arrival at dest by exhaustive search over sequences of distinct trips.

    Independent of the planner: it enumerates rides directly. Returns None when
    dest cannot be reached. Returns depart when origin == dest.
    """
    if origin == dest:
        return depart
    best = [None]
    trips = net.trips

    def dfs(stop, ready, used):
        if best[0] is not None and ready >= best[0]:
            return  # no journey from here can arrive earlier than ready
        for k, (rid, times) in enumerate(trips):
            if k in used:
                continue
            st = net.routes[rid]
            for i, s in enumerate(st):
                if s != stop or times[i] < ready:
                    continue
                for j in range(i + 1, len(st)):
                    arr = times[j]
                    if st[j] == dest:
                        if best[0] is None or arr < best[0]:
                            best[0] = arr
                    else:
                        dfs(st[j], arr + min_change, used | {k})

    dfs(origin, depart, frozenset())
    return best[0]


RIDE_RE = re.compile(r"ride (\S+) (\S+) ([0-9]{2}:[0-9]{2}) -> (\S+) ([0-9]{2}:[0-9]{2})")


def check_output(net, origin, dest, depart, min_change, out, expected):
    """Check a printed journey: arrival time, real trip pieces, continuity, change times."""
    lines = out.splitlines()
    assert lines, "no output"
    assert lines[0] == f"arrive {fmt(expected)}", (lines[0], fmt(expected))
    if origin == dest:
        assert lines == [f"arrive {fmt(expected)}"], lines
        return
    rides = []
    for line in lines[1:]:
        m = RIDE_RE.fullmatch(line)
        assert m, f"bad ride line {line!r}"
        rides.append((m[1], m[2], hm(m[3]), m[4], hm(m[5])))
    assert rides, "no rides printed"
    for rid, a, t1, b, t2 in rides:
        st = net.routes[rid]
        found = False
        for trid, times in net.trips:
            if trid != rid:
                continue
            for i in range(len(st)):
                if st[i] != a or times[i] != t1:
                    continue
                for j in range(i + 1, len(st)):
                    if st[j] == b and times[j] == t2:
                        found = True
        assert found, f"ride {rid} {a} -> {b} is not a piece of any trip"
    assert rides[0][1] == origin, rides[0]
    assert rides[0][2] >= depart, rides[0]
    for prev, cur in zip(rides, rides[1:]):
        assert cur[1] == prev[3], (prev, cur)
        assert cur[2] - prev[4] >= min_change, ("change too short", prev, cur)
    assert rides[-1][3] == dest, rides[-1]
    assert rides[-1][4] == expected, (rides[-1], fmt(expected))


def cli(path, *args):
    """Run planner.main in this process. Returns (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = planner.main([path, *args])
    return code, out.getvalue(), err.getvalue()


def run_cli(*args):
    """Run planner.py as a separate process."""
    return subprocess.run([sys.executable, PLANNER, *args], capture_output=True,
                          text=True, cwd=ROOT, timeout=300)


SHAPES = ["line", "star", "grid", "loops", "disconnected", "dense", "overnight", "duplicated"]


def _trips_for(rng, routes, lo, hi, max_per_route=2):
    trips = []
    for rid, st in routes.items():
        for _ in range(rng.randint(1, max_per_route)):
            t = rng.randint(lo, hi)
            times = [t]
            for _ in range(len(st) - 1):
                t += rng.choice([0, 1, 2, 3, 4, 5, 8, 10])
                times.append(t)
            trips.append((rid, times))
    return trips


def random_net(rng, shape):
    """Return a Net of the given shape with random timetables."""
    lo, hi = 0, 600
    if shape == "line":
        stops = [f"S{i}" for i in range(rng.randint(2, 5))]
        routes = {"L1": stops, "L2": stops[::-1]}
    elif shape == "star":
        stops = ["H", "L0", "L1", "L2"]
        routes = {"A0": ["H", "L0"], "B0": ["L0", "H"], "A1": ["H", "L1"],
                  "B1": ["L1", "H"], "C": ["L0", "H", "L2"]}
    elif shape == "grid":
        stops = [f"G{r}{c}" for r in range(2) for c in range(3)]
        routes = {}
        for r in range(2):
            routes[f"R{r}"] = [f"G{r}{c}" for c in range(3)]
        for c in range(3):
            routes[f"C{c}"] = [f"G{r}{c}" for r in range(2)]
    elif shape == "loops":
        stops = [f"S{i}" for i in range(5)]
        routes = {"X": ["S0", "S1", "S2", "S1", "S3"], "Y": ["S3", "S4", "S0"],
                  "Z": ["S4", "S2", "S0", "S1"]}
    elif shape == "disconnected":
        stops = ["A0", "A1", "A2", "B0", "B1", "B2"]
        routes = {"RA": ["A0", "A1", "A2"], "RA2": ["A2", "A0"], "RB": ["B0", "B1", "B2"]}
    elif shape == "dense":
        stops = [f"D{i}" for i in range(5)]
        routes = {}
        for k in range(3):
            length = rng.randint(2, 3)
            routes[f"Q{k}"] = [rng.choice(stops) for _ in range(length)]
            if routes[f"Q{k}"][0] == routes[f"Q{k}"][-1] and length == 2:
                routes[f"Q{k}"][-1] = stops[(stops.index(routes[f"Q{k}"][0]) + 1) % 5]
    elif shape == "overnight":
        stops = [f"N{i}" for i in range(4)]
        routes = {"M1": stops, "M2": stops[::-1]}
        lo, hi = 1380, 1500
    elif shape == "duplicated":
        stops = [f"U{i}" for i in range(4)]
        routes = {"P": stops, "Q": stops[1:]}
    else:
        raise ValueError(shape)
    trips = _trips_for(rng, routes, lo, hi)
    if shape == "duplicated":
        trips = trips + [trips[0], trips[0]]  # identical trips, kept as separate trips
    return Net(stops, routes, trips)


def random_queries(rng, net, count, depart_hi=720):
    """Yield (origin, dest, depart, min_change) queries for a network."""
    for _ in range(count):
        origin, dest = rng.choice(net.stops), rng.choice(net.stops)
        depart = rng.randint(0, depart_hi)
        min_change = rng.choice([0, 1, 2, 3, 3, 5])
        yield origin, dest, depart, min_change
