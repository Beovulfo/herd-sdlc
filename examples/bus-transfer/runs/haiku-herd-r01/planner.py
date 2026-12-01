#!/usr/bin/env python3
"""Earliest-arrival journey planner for bus timetables.

Usage:
    python3 planner.py NETWORK --from STOP --to STOP --depart TIME [--min-change MINUTES]

Exit codes: 0 journey printed, 2 no journey possible, 1 bad input.
Algorithm: Connection Scan (one pass over all bus legs sorted by departure).
Standard library only.
"""

import argparse
import bisect
import re
import sys

DEFAULT_MIN_CHANGE_MIN = 3
INF = 10 ** 18
ORIGIN = -2  # "ready source" marking the start stop
TIME_RE = re.compile(r"^(\d+):(\d{2})(?::(\d{2}))?$")
_time_cache = {}


class PlanError(Exception):
    """Input the planner cannot use. The message is shown to the user."""


class Network:
    def __init__(self):
        self.stop_ids = []
        self.stop_names = []
        self.stop_index = {}   # stop id -> index
        self.name_index = {}   # normalised name -> list of stop indices
        self.trips = []        # (route, [stop index], [arrival secs], [departure secs])

    def add_stop(self, stop_id, name, lineno):
        idx = self.stop_index.get(stop_id)
        if idx is not None:
            if self.stop_names[idx] == name:
                return  # identical repeat is accepted
            raise PlanError(
                f"line {lineno}: stop id '{stop_id}' given with two names "
                f"('{self.stop_names[idx]}' and '{name}')")
        idx = len(self.stop_ids)
        self.stop_ids.append(stop_id)
        self.stop_names.append(name)
        self.stop_index[stop_id] = idx
        self.name_index.setdefault(name, []).append(idx)

    def resolve(self, arg, label):
        """Stop id first; otherwise the exact name, which must be unique."""
        idx = self.stop_index.get(arg)
        if idx is not None:
            return idx
        matches = self.name_index.get(" ".join(arg.split()), [])
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise PlanError(
                f"{label} stop '{arg}' is ambiguous: {len(matches)} stops have that name; "
                "use the stop id")
        raise PlanError(f"unknown {label} stop '{arg}'")


class Leg:
    def __init__(self, route, board_stop, board_time, alight_stop, alight_time):
        self.route = route
        self.board_stop = board_stop
        self.board_time = board_time
        self.alight_stop = alight_stop
        self.alight_time = alight_time


class Journey:
    def __init__(self, arrival, legs):
        self.arrival = arrival
        self.legs = legs


def parse_time(text):
    """H:MM, HH:MM or HH:MM:SS; hours may exceed 23 (after midnight)."""
    cached = _time_cache.get(text)
    if cached is not None:
        return cached
    m = TIME_RE.match(text)
    if not m:
        raise PlanError(f"bad time '{text}': use H:MM, HH:MM or HH:MM:SS")
    hours, minutes, seconds = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    if minutes > 59 or seconds > 59:
        raise PlanError(f"bad time '{text}': minutes and seconds must be below 60")
    value = hours * 3600 + minutes * 60 + seconds
    _time_cache[text] = value
    return value


def format_time(sec):
    hours, rest = divmod(sec, 3600)
    minutes, seconds = divmod(rest, 60)
    if seconds:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{hours:02d}:{minutes:02d}"


def parse_network(text):
    net = Network()
    pending = []  # (lineno, route, [(stop id, arrival text, departure text)])
    for lineno, raw in enumerate(text.splitlines(), 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        parts = raw.split()
        keyword = parts[0]
        if keyword == "stop":
            if len(parts) < 3:
                raise PlanError(f"line {lineno}: 'stop' needs an id and a name")
            net.add_stop(parts[1], " ".join(parts[2:]), lineno)
        elif keyword == "trip":
            if len(parts) < 4:
                raise PlanError(f"line {lineno}: 'trip' needs a route and at least two stops")
            stops = []
            for token in parts[2:]:
                stop_id, sep, times = token.rpartition("@")
                if not sep or not stop_id or not times:
                    raise PlanError(
                        f"line {lineno}: bad stop time '{token}' (use stop@TIME or stop@ARR/DEP)")
                if "/" in times:
                    arr_text, dep_text = times.split("/", 1)
                else:
                    arr_text = dep_text = times
                stops.append((stop_id, arr_text, dep_text))
            pending.append((lineno, parts[1], stops))
        else:
            raise PlanError(f"line {lineno}: unknown keyword '{keyword}' (use 'stop' or 'trip')")

    if not net.stop_ids:
        raise PlanError("the network file has no stops")

    for lineno, route, stops in pending:
        idxs, arrs, deps = [], [], []
        for stop_id, arr_text, dep_text in stops:
            idx = net.stop_index.get(stop_id)
            if idx is None:
                raise PlanError(f"line {lineno}: trip {route} uses unknown stop '{stop_id}'")
            try:
                arr, dep = parse_time(arr_text), parse_time(dep_text)
            except PlanError as exc:
                raise PlanError(f"line {lineno}: {exc}")
            if arr > dep:
                raise PlanError(f"line {lineno}: trip {route} arrives after it leaves at '{stop_id}'")
            if deps and deps[-1] > arr:
                raise PlanError(f"line {lineno}: trip {route} goes backwards in time at '{stop_id}'")
            idxs.append(idx)
            arrs.append(arr)
            deps.append(dep)
        net.trips.append((route, idxs, arrs, deps))
    return net


def load_network(path):
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        raise PlanError(f"cannot read network file '{path}': {exc.strerror or exc}")
    except UnicodeDecodeError:
        raise PlanError(f"network file '{path}' is not UTF-8 text")
    return parse_network(text)


def build_connections(net):
    """One tuple per bus leg: (departure, arrival, from stop, to stop, trip), sorted."""
    conns = []
    for trip_no, (_, stops, arrs, deps) in enumerate(net.trips):
        for k in range(len(stops) - 1):
            conns.append((deps[k], arrs[k + 1], stops[k], stops[k + 1], trip_no))
    conns.sort()
    return conns


def plan(net, origin, dest, depart, min_change):
    """Earliest arrival at dest. min_change is in seconds. Returns Journey or None."""
    if origin == dest:
        return Journey(depart, [])
    conns = build_connections(net)
    dep_times = [c[0] for c in conns]
    n = len(conns)
    ready = [INF] * len(net.stop_ids)      # earliest time a change can start at a stop
    ready_src = [None] * len(net.stop_ids)  # leg (or ORIGIN) that set ready
    ready[origin] = depart
    ready_src[origin] = ORIGIN
    boarded = {}                            # trip -> (boarding leg, ready source)
    best_arr = INF
    best_conn = None

    i = bisect.bisect_left(dep_times, depart)
    while i < n:
        dep_t = dep_times[i]
        if dep_t > best_arr:
            break
        j = bisect.bisect_right(dep_times, dep_t, i)
        # Legs leaving at the same time may depend on each other (zero-length legs):
        # repeat the group until nothing changes.
        changed = True
        while changed:
            changed = False
            for c in range(i, j):
                _, arr_t, dep_s, arr_s, trip = conns[c]
                if trip not in boarded:
                    if ready[dep_s] > dep_t:
                        continue
                    boarded[trip] = (c, ready_src[dep_s])
                    changed = True
                if arr_s == dest and arr_t < best_arr:
                    best_arr, best_conn = arr_t, c
                cand = arr_t + min_change
                if cand < ready[arr_s]:
                    ready[arr_s] = cand
                    ready_src[arr_s] = c
                    changed = True
        i = j

    if best_conn is None:
        return None
    legs = []
    alight = best_conn
    while True:
        trip = conns[alight][4]
        board, src = boarded[trip]
        legs.append(Leg(net.trips[trip][0], conns[board][2], conns[board][0],
                        conns[alight][3], conns[alight][1]))
        if src == ORIGIN:
            break
        alight = src
    legs.reverse()
    return Journey(best_arr, legs)


def format_journey(net, journey, dest):
    """The lines the CLI prints for a journey."""
    lines = [f"Arrive {net.stop_ids[dest]} at {format_time(journey.arrival)}"]
    for k, leg in enumerate(journey.legs):
        if k > 0:
            lines.append(f"Change at {net.stop_ids[leg.board_stop]}")
        lines.append(
            f"Take {leg.route} from {net.stop_ids[leg.board_stop]} at {format_time(leg.board_time)} "
            f"to {net.stop_ids[leg.alight_stop]} at {format_time(leg.alight_time)}")
    return lines


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise PlanError(message)


def build_parser():
    parser = _Parser(prog="planner.py", description="Earliest-arrival bus journey planner.")
    parser.add_argument("network", help="network text file")
    parser.add_argument("--from", dest="origin", required=True,
                        help="start stop: id or exact name")
    parser.add_argument("--to", dest="dest", required=True,
                        help="destination stop: id or exact name")
    parser.add_argument("--depart", required=True,
                        help="departure time: H:MM, HH:MM or HH:MM:SS")
    parser.add_argument("--min-change", type=int, default=DEFAULT_MIN_CHANGE_MIN,
                        help="minimum change time in minutes (default 3)")
    return parser


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
        if args.min_change < 0:
            raise PlanError("--min-change must be 0 or more minutes")
        depart = parse_time(args.depart)
        net = load_network(args.network)
        origin = net.resolve(args.origin, "from")
        dest = net.resolve(args.dest, "to")
        journey = plan(net, origin, dest, depart, args.min_change * 60)
    except PlanError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # never show a traceback to the user
        print(f"error: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1
    if journey is None:
        print(f"No journey possible from {args.origin} to {args.dest} "
              f"departing {format_time(depart)}")
        return 2
    for line in format_journey(net, journey, dest):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
