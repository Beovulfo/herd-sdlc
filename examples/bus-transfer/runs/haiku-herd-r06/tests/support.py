"""Shared test helpers.

The oracle and the feed maker live here, apart from busplan, so the tests check
busplan against code that does not share its search.
"""

import contextlib
import heapq
import io
import itertools
import json
import os
import random
import re
import tempfile

from busplan.cli import main as cli_main

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MC_CHOICES = (0, 180, 600)  # change times in seconds: none, 3 minutes, 10 minutes
SHAPES = ("random", "line", "star", "grid", "loops", "overtake", "disconnected",
          "midnight", "dupnames", "empty", "one_stop")


HAND_FEED = {
    "stops": [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Beta"},
              {"id": "C", "name": "Gamma"}, {"id": "D", "name": "Delta"}],
    "routes": [
        {"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]},
        {"id": "R2", "stops": ["B", "D"], "trips": [["08:12", "08:25"], ["08:13", "08:40"]]},
        {"id": "R3", "stops": ["A", "C", "D"], "trips": [["08:05", "08:20", "08:50"]]},
    ],
}
HAND_TEXT = ("Arrive D 08:40:00\nLeg 1: R1 A 08:00:00 -> B 08:10:00\n"
             "Change at B\nLeg 2: R2 B 08:13:00 -> D 08:40:00\n")


def secs(text):
    m = re.fullmatch(r"(\d+):(\d\d)(?::(\d\d))?", text)
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3] or 0)


def pair(entry):
    if isinstance(entry, str):
        t = secs(entry)
        return t, t
    return secs(entry[0]), secs(entry[1])


def fmt(sec):
    h, rest = divmod(sec, 3600)
    m, s = divmod(rest, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def hhmm(minute):
    return f"{minute // 60:02d}:{minute % 60:02d}"


def oracle(feed, start, dest, depart, mc):
    """Earliest arrival at dest in seconds, or None. Dijkstra over bus positions.

    Nodes: F = waiting at a stop from a time on; D = leaving a position on a bus;
    A = arriving at a position on a bus. Alighting then boarding again needs mc.
    """
    if start == dest:
        return depart
    trips = []
    boardable = {}
    for route in feed["routes"]:
        for entries in route["trips"]:
            ti = len(trips)
            trips.append((route["stops"], [pair(e) for e in entries]))
            for pos, stop in enumerate(route["stops"]):
                boardable.setdefault(stop, []).append((ti, pos))
    tick = itertools.count()
    heap = [(depart, next(tick), ("F", start, depart))]
    seen = set()
    while heap:
        t, _, node = heapq.heappop(heap)
        if node in seen:
            continue
        seen.add(node)
        if node[0] == "F":
            _, stop, ready = node
            for ti, pos in boardable.get(stop, []):
                dep = trips[ti][1][pos][1]
                if dep >= ready:
                    heapq.heappush(heap, (dep, next(tick), ("D", ti, pos)))
        elif node[0] == "D":
            _, ti, pos = node
            times = trips[ti][1]
            if pos + 1 < len(times):
                heapq.heappush(heap, (times[pos + 1][0], next(tick), ("A", ti, pos + 1)))
        else:
            _, ti, pos = node
            stops, times = trips[ti]
            if stops[pos] == dest:
                return t  # first arrival at dest to leave the heap is the earliest
            heapq.heappush(heap, (times[pos][1], next(tick), ("D", ti, pos)))
            heapq.heappush(heap, (t + mc, next(tick), ("F", stops[pos], t + mc)))
    return None


def _entry(arr, dep):
    return hhmm(arr) if arr == dep else [hhmm(arr), hhmm(dep)]


def make_feed(rng, shape):
    """A random feed dict of the given shape."""
    if shape == "one_stop":
        return {"stops": [{"id": "A", "name": "Alpha"}], "routes": []}
    n = 9 if shape == "grid" else rng.randint(4, 7)
    ids = [f"S{i}" for i in range(n)]
    names = [f"Stop {i}" for i in range(n)]
    if shape == "dupnames":
        names = [f"Hub {i % 2}" for i in range(n)]
    stops = [{"id": i, "name": nm} for i, nm in zip(ids, names)]
    routes = []
    if shape == "empty":
        return {"stops": stops, "routes": routes}
    lo, hi = (23 * 60, 25 * 60 + 30) if shape == "midnight" else (6 * 60, 9 * 60 + 30)

    def add(rid, seq, n_trips):
        trips = []
        for _ in range(n_trips):
            t = rng.randint(lo, hi)
            entries = []
            for pos in range(len(seq)):
                if pos:
                    t += rng.randint(1, 12)
                dwell = rng.choice((0, 0, 0, 1, 2))
                entries.append(_entry(t, t + dwell))
                t += dwell
            trips.append(entries)
        routes.append({"id": rid, "stops": seq, "trips": trips})

    if shape == "grid":
        for k, seq in enumerate([ids[0:3], ids[3:6], ids[6:9], ids[0::3], ids[1::3], ids[2::3]]):
            add(f"G{k}", seq, rng.randint(1, 3))
    elif shape == "star":
        hub = ids[0]
        for k, spoke in enumerate(ids[1:]):
            add(f"O{k}", [hub, spoke], rng.randint(1, 3))
            add(f"I{k}", [spoke, hub], rng.randint(1, 3))
    elif shape == "line":
        add("L1", ids, rng.randint(1, 3))
        add("L2", ids[::-1], rng.randint(1, 3))
    else:
        groups = [ids[: n // 2], ids[n // 2:]] if shape == "disconnected" else [ids]
        for g, group in enumerate(groups):
            for r in range(rng.randint(1, 4)):
                k = rng.randint(2, min(5, len(group)))
                seq = rng.sample(group, k)
                if shape == "loops":
                    seq = seq + [seq[rng.randrange(k)]]
                add(f"R{g}{r}", seq, rng.randint(0, 4))
    return {"stops": stops, "routes": routes}


def queries(rng, feed, count):
    """Random (start, dest, depart seconds, min change seconds) questions for a feed."""
    ids = [s["id"] for s in feed["stops"]]
    for _ in range(count):
        depart = rng.choice(["05:50", "08:00", "09:30", "23:55", "24:30"])
        yield rng.choice(ids), rng.choice(ids), secs(depart), rng.choice(MC_CHOICES)


def as_dict(journey):
    """A journey in the JSON shape the CLI prints, for replay checks."""
    return {
        "arrival": fmt(journey.arrival),
        "legs": [{"route": leg.route, "trip": leg.trip, "from": leg.board, "to": leg.alight,
                  "depart": fmt(leg.depart), "arrive": fmt(leg.arrive)} for leg in journey.legs],
        "changes": list(journey.changes),
    }


def check_legs(tc, feed, start, dest, depart, mc, out):
    """Replay a journey dict against the feed dict and assert every rule."""
    legs = out["legs"]
    if not legs:
        tc.assertEqual(start, dest)
        tc.assertEqual(out["arrival"], fmt(depart))
        tc.assertEqual(out["changes"], [])
        return
    routes = {r["id"]: r for r in feed["routes"]}
    tc.assertEqual(legs[0]["from"], start)
    tc.assertEqual(legs[-1]["to"], dest)
    tc.assertEqual(out["arrival"], legs[-1]["arrive"])
    tc.assertEqual(len(out["changes"]), len(legs) - 1)
    prev = None
    for k, leg in enumerate(legs):
        route = routes[leg["route"]]
        trip = route["trips"][leg["trip"]]
        dep_s, arr_s = secs(leg["depart"]), secs(leg["arrive"])
        riding = any(
            route["stops"][p] == leg["from"] and route["stops"][q] == leg["to"]
            and pair(trip[p])[1] == dep_s and pair(trip[q])[0] == arr_s
            for p in range(len(route["stops"])) for q in range(p + 1, len(route["stops"])))
        tc.assertTrue(riding, f"leg {k + 1} is not a ride on that trip: {leg}")
        if prev is None:
            tc.assertGreaterEqual(dep_s, depart)
        else:
            tc.assertEqual(out["changes"][k - 1], leg["from"])
            tc.assertEqual(prev["to"], leg["from"])
            gap = dep_s - secs(prev["arrive"])
            tc.assertGreaterEqual(gap, mc, f"change at {leg['from']} gives {gap}s, need {mc}s")
        prev = leg


def run_cli(feed_path, args):
    """Run the CLI in this process. Return (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli_main([feed_path, *args])
    return code, out.getvalue(), err.getvalue()


def run_cli_feed(feed, args):
    """Write a feed dict to a temporary file and run the CLI on it."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "feed.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(feed, fh)
        return run_cli(path, args)
