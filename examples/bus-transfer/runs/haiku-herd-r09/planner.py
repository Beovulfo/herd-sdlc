#!/usr/bin/env python3
"""Earliest-arrival journey planner for city bus networks.

Network file, one record per line. Blank lines and text after '#' are ignored.

  stop ID [name]               a stop; the name is optional and may contain spaces
  route RID STOP1 STOP2 ...    a route: its stops in order (at least 2; a stop may repeat)
  trip RID T1 T2 ...           one trip of a route: one time per stop, never decreasing

Times are HH:MM (or HH:MM:00), hours 0 to 47 so trips may run past midnight.
Any broken record refuses the whole file.

Usage:
  planner.py NETWORK --from STOP --to STOP --depart HH:MM [--min-change N]

Output: "arrive HH:MM", then one "ride ROUTE FROM_STOP HH:MM -> TO_STOP HH:MM"
line per bus. A change happens where one ride ends and the next begins.

Exit codes: 0 journey printed, 2 bad input (one stderr line), 3 no journey (stdout empty).

Method: connection scan. Every hop of every trip is a connection, sorted by
departure time. One pass over the connections in time order finds the earliest
arrival at the destination. A trip is boarded at its first reachable connection.
Boarding another trip at a stop needs the arrival there plus the minimum change time.
"""

import argparse
import re
import sys

DEFAULT_MIN_CHANGE = 3
MAX_HOUR = 47
INF = 1 << 60
TIME_RE = re.compile(r"([0-9]{1,2}):([0-9]{2})(?::00)?")
START = object()  # marks a journey that starts at the origin (no change time needed)


class PlanError(Exception):
    """Bad input. Reported on one stderr line; exit 2."""


class NoJourney(Exception):
    """No journey exists. Reported on stderr; exit 3."""


def parse_time(text):
    """Return minutes after midnight, or None when the text is not a valid time."""
    m = TIME_RE.fullmatch(text)
    if m is None:
        return None
    hours, minutes = int(m.group(1)), int(m.group(2))
    if hours > MAX_HOUR or minutes > 59:
        return None
    return hours * 60 + minutes


def fmt_time(t):
    return f"{t // 60:02d}:{t % 60:02d}"


class Network:
    def __init__(self):
        self.stop_ids = []      # stop index -> stop id
        self.stop_index = {}    # stop id -> stop index
        self.route_stops = {}   # route id -> list of stop ids
        self.trip_route = []    # trip index -> route id
        self.connections = []   # sorted (dep, trip, seq, from, arr, to)


def parse_network(text):
    net = Network()
    route_lines = {}     # route id -> line number
    trip_records = []    # (line number, tokens), checked once all stops are known

    for lineno, raw in enumerate(text.splitlines(), start=1):
        parts = raw.split("#", 1)[0].split()
        if not parts:
            continue
        kind = parts[0]
        if kind == "stop":
            if len(parts) < 2:
                raise PlanError(f"line {lineno}: stop needs an ID")
            sid = parts[1]
            if sid in net.stop_index:
                raise PlanError(f"line {lineno}: stop {sid} is defined twice")
            net.stop_index[sid] = len(net.stop_ids)
            net.stop_ids.append(sid)
        elif kind == "route":
            if len(parts) < 4:
                raise PlanError(f"line {lineno}: route needs an ID and at least 2 stops")
            rid = parts[1]
            if rid in net.route_stops:
                raise PlanError(f"line {lineno}: route {rid} is defined twice")
            net.route_stops[rid] = parts[2:]
            route_lines[rid] = lineno
        elif kind == "trip":
            trip_records.append((lineno, parts))
        else:
            raise PlanError(f"line {lineno}: unknown directive {kind!r}")

    route_idx = {}
    for rid, lineno in route_lines.items():
        for sid in net.route_stops[rid]:
            if sid not in net.stop_index:
                raise PlanError(f"line {lineno}: route {rid} uses unknown stop {sid}")
        route_idx[rid] = [net.stop_index[s] for s in net.route_stops[rid]]

    connections = []
    for lineno, parts in trip_records:
        if len(parts) < 2:
            raise PlanError(f"line {lineno}: trip needs a route ID")
        rid = parts[1]
        if rid not in route_idx:
            raise PlanError(f"line {lineno}: trip for unknown route {rid}")
        stops = route_idx[rid]
        time_tokens = parts[2:]
        if len(time_tokens) != len(stops):
            raise PlanError(
                f"line {lineno}: trip {rid} has {len(time_tokens)} times "
                f"for {len(stops)} stops"
            )
        times = []
        for token in time_tokens:
            t = parse_time(token)
            if t is None:
                raise PlanError(f"line {lineno}: bad time {token!r}: use HH:MM")
            if times and t < times[-1]:
                raise PlanError(f"line {lineno}: times go backwards at {token}")
            times.append(t)
        k = len(net.trip_route)
        net.trip_route.append(rid)
        for i in range(len(stops) - 1):
            connections.append((times[i], k, i, stops[i], times[i + 1], stops[i + 1]))

    connections.sort()
    net.connections = connections
    return net


def earliest_journey(net, origin, dest, depart, min_change):
    """Return (arrival minute, rides) for the earliest arrival at dest.

    rides is a list of (route id, from stop index, departure, to stop index, arrival).
    Raises NoJourney when dest cannot be reached.
    """
    n = len(net.stop_ids)
    ready = [INF] * n           # earliest time a bus change can board at each stop
    ready_src = [None] * n      # arrival record that gives that time
    ready[origin] = depart
    ready_src[origin] = START
    boarded = [None] * len(net.trip_route)  # trip -> (from, departure, prev source)
    best_time = INF
    best_arrival = None

    for dep, trip, _seq, frm, arr, to in net.connections:
        if dep > best_time:
            break
        info = boarded[trip]
        if info is None:
            if ready[frm] > dep:
                continue
            info = (frm, dep, ready_src[frm])
            boarded[trip] = info
        if to == dest:
            if arr < best_time:
                best_time = arr
                best_arrival = (trip, to, arr)
        else:
            candidate = arr + min_change
            if candidate < ready[to]:
                ready[to] = candidate
                ready_src[to] = (trip, to, arr)

    if best_arrival is None:
        raise NoJourney()

    rides = []
    arrival = best_arrival
    while True:
        trip, to, arr = arrival
        frm, dep, prev = boarded[trip]
        rides.append((net.trip_route[trip], frm, dep, to, arr))
        if prev is START:
            break
        arrival = prev
    rides.reverse()
    return best_time, rides


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise PlanError(message)


def build_parser():
    p = _Parser(prog="planner.py", description="Earliest-arrival bus journey planner.")
    p.add_argument("network", help="network file")
    p.add_argument("--from", dest="origin", required=True, metavar="STOP")
    p.add_argument("--to", dest="dest", required=True, metavar="STOP")
    p.add_argument("--depart", required=True, metavar="HH:MM")
    p.add_argument("--min-change", default=str(DEFAULT_MIN_CHANGE), metavar="N",
                   help="minutes needed to change buses (default 3)")
    return p


def _run(args):
    try:
        with open(args.network, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        raise PlanError(f"cannot read {args.network}: {e.strerror}")
    except UnicodeDecodeError:
        raise PlanError(f"{args.network} is not UTF-8 text")

    depart = parse_time(args.depart)
    if depart is None:
        raise PlanError(f"bad time {args.depart!r}: use HH:MM")
    try:
        min_change = int(args.min_change)
    except ValueError:
        raise PlanError(f"bad --min-change {args.min_change!r}: use a whole number of minutes")
    if min_change < 0:
        raise PlanError(f"bad --min-change {args.min_change!r}: must be 0 or more")

    net = parse_network(text)
    for name in (args.origin, args.dest):
        if name not in net.stop_index:
            raise PlanError(f"unknown stop {name}")
    origin = net.stop_index[args.origin]
    dest = net.stop_index[args.dest]

    if origin == dest:
        print(f"arrive {fmt_time(depart)}")
        return 0

    try:
        arrival, rides = earliest_journey(net, origin, dest, depart, min_change)
    except NoJourney:
        raise NoJourney(
            f"no route from {args.origin} to {args.dest} departing {fmt_time(depart)}"
        )
    print(f"arrive {fmt_time(arrival)}")
    for route, frm, dep, to, arr in rides:
        print(f"ride {route} {net.stop_ids[frm]} {fmt_time(dep)} -> "
              f"{net.stop_ids[to]} {fmt_time(arr)}")
    return 0


def main(argv=None):
    """Run the planner. Returns the exit code; prints results and errors."""
    try:
        args = build_parser().parse_args(argv)
        return _run(args)
    except PlanError as e:
        print(f"planner.py: error: {e}", file=sys.stderr)
        return 2
    except NoJourney as e:
        print(f"no journey: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
