#!/usr/bin/env python3
"""Earliest-arrival journey planner for bus timetables (Python 3 standard library only).

Feed: one record per line. Blank lines and lines starting with '#' are ignored.
  stop ID [name ...]              a stop (a repeat is accepted only with the same name)
  route ID STOP STOP [STOP ...]   the stops a route visits, in order
  trip TRIP ROUTE T1 ... Tn       one time per stop of ROUTE, never decreasing
  conn TRIP FROM DEP TO ARR       one leg of a bus; the legs of one TRIP chain in file order
  query FROM TO TIME              exactly one
Times are H:MM or HH:MM after midnight of one service day; hours may be 24 or more (25:10).

Usage: python3 planner.py FEED [--min-change MIN]     (MIN defaults to 3 minutes)
Stdout: one 'ride TRIP FROM DEP TO ARR' line per bus, then 'arrive HH:MM'. Exit 0.
Stderr and exit 1: bad input. Stderr and exit 3: no journey possible.

Method: Dijkstra over stops by arrival time. A stop reached at time a can be left by any
bus departing at or after a + MIN (the start stop has no minimum). Riding a bus costs no
change, so each bus is ridden from its earliest boarding point only once. Exact for any
timetable, including buses that overtake each other.
"""
import heapq
import re
import sys
from bisect import bisect_left

DEFAULT_MIN_CHANGE = 3
_TIME = re.compile(r"(\d{1,3}):(\d{2})")
INF = float("inf")


class PlanError(Exception):
    """Bad input. The message names the line and the problem."""


def parse_time(tok, where):
    m = _TIME.fullmatch(tok)
    if m is None or int(m.group(2)) > 59:
        raise PlanError(f"{where}: bad time '{tok}', use H:MM or HH:MM")
    return int(m.group(1)) * 60 + int(m.group(2))


def fmt_time(t):
    return f"{t // 60:02d}:{t % 60:02d}"


class Network:
    """Stops are indexed 0..n-1. A route is a list of stop indexes. A trip is
    (trip id, route index, dep times, arr times), one time per route position:
    a bus boards at position j at dep[j] and gets off at position k at arr[k]."""

    def __init__(self, stop_ids, routes, trips):
        self.stop_ids = stop_ids
        self.index = {sid: i for i, sid in enumerate(stop_ids)}
        self.routes = routes
        self.trips = trips
        # boarding[p] = sorted (dep time, trip no, position) for every boardable position at p
        self.boarding = [[] for _ in stop_ids]
        for g, (_, r, dep, _) in enumerate(trips):
            stops = routes[r]
            for j in range(len(stops) - 1):
                self.boarding[stops[j]].append((dep[j], g, j))
        for lst in self.boarding:
            lst.sort()


def load(text):
    """Parse a feed. Returns (Network, (from id, to id, depart minutes))."""
    stops = {}        # id -> name
    route_defs = {}   # id -> (where, [stop ids])
    trip_defs = []    # (where, trip id, route id, times)
    conn_legs = {}    # trip id -> [(where, from, dep, to, arr)]
    query = None
    records = 0
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        where = f"line {lineno}"
        tok = line.split()
        word, args = tok[0], tok[1:]
        records += 1
        if word == "stop":
            if not args:
                raise PlanError(f"{where}: stop needs an id")
            name = " ".join(args[1:]) or args[0]
            if stops.get(args[0], name) != name:
                raise PlanError(f"{where}: stop {args[0]} is defined twice with different names")
            stops[args[0]] = name
        elif word == "route":
            if len(args) < 3:
                raise PlanError(f"{where}: route needs an id and at least two stops")
            if args[0] in route_defs:
                raise PlanError(f"{where}: route {args[0]} is defined twice")
            route_defs[args[0]] = (where, args[1:])
        elif word == "trip":
            if len(args) < 3:
                raise PlanError(f"{where}: trip needs an id, a route and times")
            trip_defs.append((where, args[0], args[1], [parse_time(x, where) for x in args[2:]]))
        elif word == "conn":
            if len(args) != 5:
                raise PlanError(f"{where}: conn needs TRIP FROM DEP TO ARR")
            dep = parse_time(args[2], where)
            arr = parse_time(args[4], where)
            if arr < dep:
                raise PlanError(f"{where}: conn {args[0]} arrives before it leaves")
            conn_legs.setdefault(args[0], []).append((where, args[1], dep, args[3], arr))
        elif word == "query":
            if len(args) != 3:
                raise PlanError(f"{where}: query needs FROM TO TIME")
            if query is not None:
                raise PlanError(f"{where}: a second query; the feed needs exactly one")
            query = (args[0], args[1], parse_time(args[2], where))
        else:
            raise PlanError(f"{where}: unknown record '{word}'")
    if records == 0:
        raise PlanError("feed is empty")
    if query is None:
        raise PlanError("feed has no query line")

    stop_ids = list(stops)
    index = {sid: i for i, sid in enumerate(stop_ids)}

    def stop_no(sid, where):
        if sid not in index:
            raise PlanError(f"{where}: unknown stop '{sid}'")
        return index[sid]

    routes = []
    route_no = {}
    for rid, (where, seq) in route_defs.items():
        route_no[rid] = len(routes)
        routes.append([stop_no(s, where) for s in seq])

    trips = []
    trip_ids = set()
    for where, tid, rid, times in trip_defs:
        if tid in trip_ids or tid in conn_legs:
            raise PlanError(f"{where}: trip {tid} is defined twice")
        if rid not in route_no:
            raise PlanError(f"{where}: unknown route '{rid}'")
        r = route_no[rid]
        if len(times) != len(routes[r]):
            raise PlanError(f"{where}: trip {tid} has {len(times)} times but route {rid} has {len(routes[r])} stops")
        if any(b < a for a, b in zip(times, times[1:])):
            raise PlanError(f"{where}: trip {tid} has a decreasing time")
        trip_ids.add(tid)
        trips.append((tid, r, times, times))

    for tid, legs in conn_legs.items():
        seq = [stop_no(legs[0][1], legs[0][0])]
        dep = [legs[0][2]]
        arr = [legs[0][2]]
        prev_to = prev_arr = None
        for where, frm, d, to, a in legs:
            if prev_to is not None:
                if frm != prev_to:
                    raise PlanError(f"{where}: conn {tid} does not continue from {prev_to}")
                if d < prev_arr:
                    raise PlanError(f"{where}: conn {tid} leaves before the bus arrives")
                dep[-1] = d
            seq.append(stop_no(to, where))
            arr.append(a)
            dep.append(a)
            prev_to, prev_arr = to, a
        routes.append(seq)
        trips.append((tid, len(routes) - 1, dep, arr))

    return Network(stop_ids, routes, trips), query


def plan(net, from_id, to_id, depart, min_change=DEFAULT_MIN_CHANGE):
    """Earliest arrival at to_id for a start at from_id no earlier than depart.
    Returns (arrival minutes, legs) or None when no journey is possible.
    legs: list of (trip id, from id, dep, to id, arr) in travel order."""
    for sid in (from_id, to_id):
        if sid not in net.index:
            raise PlanError(f"unknown stop '{sid}' in query")
    s = net.index[from_id]
    t = net.index[to_id]
    if s == t:
        return depart, []
    n = len(net.stop_ids)
    best = [INF] * n
    best[s] = depart
    parent = [None] * n
    done = [False] * n
    ridden = {}  # trip no -> lowest boarding position already ridden
    heap = [(depart, s)]
    while heap:
        arr, p = heapq.heappop(heap)
        if done[p] or arr > best[p]:
            continue
        done[p] = True
        if p == t:
            break
        ready = arr if p == s else arr + min_change
        lst = net.boarding[p]
        for k in range(bisect_left(lst, (ready,)), len(lst)):
            dep, g, j = lst[k]
            r = ridden.get(g)
            if r is not None and r <= j:
                continue
            ridden[g] = j
            _, route, tdep, tarr = net.trips[g]
            stops = net.routes[route]
            for q in range(j + 1, len(stops)):
                a = tarr[q]
                m = stops[q]
                if a < best[m]:
                    best[m] = a
                    parent[m] = (p, g, j, q)
                    heapq.heappush(heap, (a, m))
    if not done[t]:
        return None
    legs = []
    m = t
    while m != s:
        p, g, j, q = parent[m]
        tid, route, tdep, tarr = net.trips[g]
        legs.append((tid, net.stop_ids[p], tdep[j], net.stop_ids[m], tarr[q]))
        m = p
    legs.reverse()
    return best[t], legs


def _args(argv):
    path = None
    min_change = DEFAULT_MIN_CHANGE
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--min-change":
            if i + 1 >= len(argv):
                raise PlanError("--min-change needs a value")
            v = argv[i + 1]
            if not v.isdigit():
                raise PlanError(f"--min-change must be a whole number of minutes, not '{v}'")
            min_change = int(v)
            i += 2
        elif a.startswith("-"):
            raise PlanError(f"unknown option '{a}'")
        elif path is None:
            path = a
            i += 1
        else:
            raise PlanError("give one feed file")
    if path is None:
        raise PlanError("usage: planner.py FEED [--min-change MIN]")
    return path, min_change


def main(argv):
    try:
        path, min_change = _args(argv)
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        net, (src, dst, depart) = load(text)
        result = plan(net, src, dst, depart, min_change)
    except PlanError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read feed: {e}", file=sys.stderr)
        return 1
    if result is None:
        print(f"no journey possible from {src} to {dst} departing {fmt_time(depart)}", file=sys.stderr)
        return 3
    arrival, legs = result
    for tid, a, d, b, arr in legs:
        print(f"ride {tid} {a} {fmt_time(d)} {b} {fmt_time(arr)}")
    print(f"arrive {fmt_time(arrival)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
