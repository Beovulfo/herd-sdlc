#!/usr/bin/env python3
"""Earliest-arrival journey planner for bus networks.

Usage: python3 planner.py FILE

FILE is one JSON object with:
  stops            list of stop ids (strings), or objects {"id": ..., "name": ...}
  routes           list of {"id", "stops": [stop ids], and either
                   "trips": [[time per stop], ...]
                   or "frequency": {"first", "last", "every_min", "offsets_min"}}
  min_transfer_min optional whole minutes needed to change buses (default 3)
  query            {"from": stop id, "to": stop id, "depart": "HH:MM"}

Times are on one service day. Hours may be 24 or more ("25:10").

Exit codes: 0 journey printed, 1 no journey (one line on stderr),
2 bad input (one "error:" line on stderr).

Method: connection scan. All bus runs are cut into connections (one stop to the
next stop of a run), sorted by departure time, and scanned once. A run, once
boarded, is ridden on without any change time. Boarding another run at a stop
needs the arrival there plus the change time.
"""

import bisect
import json
import re
import sys

DEFAULT_MIN_TRANSFER_MIN = 3
TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$")
INF = float("inf")


class InputError(Exception):
    """The input file breaks the format. Reported with exit code 2."""


class Network:
    def __init__(self):
        self.stop_ids = []          # index -> stop id
        self.stop_index = {}        # stop id -> index
        self.trip_route = []        # trip index -> route id
        self.conns = []             # (dep, arr, from_stop, to_stop, trip), sorted by dep
        self.conn_deps = []         # departure times of conns, for bisect
        self.min_transfer = DEFAULT_MIN_TRANSFER_MIN * 60


def is_int(value):
    return type(value) is int


def parse_time(value, what):
    """Return seconds after midnight of the service day."""
    if not isinstance(value, str):
        raise InputError(f"{what} must be a time string such as 08:05, not {value!r}")
    match = TIME_RE.match(value.strip())
    if not match:
        raise InputError(f"{what} is not a time (HH:MM, H:MM or HH:MM:SS): {value!r}")
    hours, minutes = int(match.group(1)), int(match.group(2))
    seconds = int(match.group(3) or 0)
    if minutes > 59 or seconds > 59:
        raise InputError(f"{what} has minutes or seconds above 59: {value!r}")
    return hours * 3600 + minutes * 60 + seconds


def format_time(seconds):
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if secs:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{hours:02d}:{minutes:02d}"


def load_stops(net, raw_stops):
    if not isinstance(raw_stops, list) or not raw_stops:
        raise InputError("stops must be a non-empty list")
    seen = {}
    for entry in raw_stops:
        if isinstance(entry, str):
            stop_id, record = entry, (entry, None)
        elif isinstance(entry, dict):
            stop_id = entry.get("id")
            name = entry.get("name")
            if not isinstance(stop_id, str):
                raise InputError(f"stop has no string id: {entry!r}")
            if name is not None and not isinstance(name, str):
                raise InputError(f"name of stop {stop_id} must be a string")
            record = (stop_id, name)
        else:
            raise InputError(f"stop must be an id string or an object: {entry!r}")
        if stop_id == "":
            raise InputError("stop id must not be empty")
        if stop_id in seen:
            if seen[stop_id] != record:
                raise InputError(f"stop {stop_id} is given twice with different data")
            continue
        seen[stop_id] = record
        net.stop_index[stop_id] = len(net.stop_ids)
        net.stop_ids.append(stop_id)


def expand_frequency(freq, stop_count, route_id):
    if not isinstance(freq, dict):
        raise InputError(f"route {route_id}: frequency must be an object")
    first = parse_time(freq.get("first"), f"route {route_id} first")
    last = parse_time(freq.get("last"), f"route {route_id} last")
    every = freq.get("every_min")
    offsets = freq.get("offsets_min")
    if not is_int(every) or every < 1:
        raise InputError(f"route {route_id}: every_min must be a whole number of minutes, 1 or more")
    if last < first:
        raise InputError(f"route {route_id}: last is before first")
    if not isinstance(offsets, list) or len(offsets) != stop_count:
        raise InputError(f"route {route_id}: offsets_min needs one number per stop")
    for i, off in enumerate(offsets):
        if not is_int(off) or off < 0:
            raise InputError(f"route {route_id}: offsets_min must be whole minutes, 0 or more")
        if i and off < offsets[i - 1]:
            raise InputError(f"route {route_id}: offsets_min goes backwards")
    trips = []
    start = first
    while start <= last:
        trips.append([start + 60 * off for off in offsets])
        start += 60 * every
    return trips


def explicit_trips(raw_trips, stop_count, route_id):
    if not isinstance(raw_trips, list):
        raise InputError(f"route {route_id}: trips must be a list")
    trips = []
    for trip in raw_trips:
        if not isinstance(trip, list) or len(trip) != stop_count:
            raise InputError(f"route {route_id}: each trip needs one time per stop ({stop_count})")
        times = [parse_time(t, f"route {route_id} trip time") for t in trip]
        for i in range(1, len(times)):
            if times[i] < times[i - 1]:
                raise InputError(f"route {route_id}: a trip goes backwards in time")
        trips.append(times)
    return trips


def load_routes(net, raw_routes):
    if not isinstance(raw_routes, list):
        raise InputError("routes must be a list")
    definitions = {}
    runs = []  # (route id, stop indexes, times in seconds)
    for route in raw_routes:
        if not isinstance(route, dict):
            raise InputError(f"route must be an object: {route!r}")
        route_id = route.get("id")
        if not isinstance(route_id, str) or route_id == "":
            raise InputError(f"route has no id: {route!r}")
        seq = route.get("stops")
        if not isinstance(seq, list) or len(seq) < 2:
            raise InputError(f"route {route_id} needs a list of at least 2 stops")
        for stop_id in seq:
            if stop_id not in net.stop_index:
                raise InputError(f"route {route_id} uses unknown stop {stop_id}")
        has_trips, has_freq = "trips" in route, "frequency" in route
        if has_trips == has_freq:
            raise InputError(f"route {route_id} needs exactly one of trips or frequency")
        if has_trips:
            times = explicit_trips(route["trips"], len(seq), route_id)
        else:
            times = expand_frequency(route["frequency"], len(seq), route_id)
        indexes = tuple(net.stop_index[s] for s in seq)
        key = (indexes, tuple(tuple(t) for t in times))
        if route_id in definitions:
            if definitions[route_id] != key:
                raise InputError(f"route {route_id} is given twice with different data")
            continue
        definitions[route_id] = key
        for trip in times:
            runs.append((route_id, indexes, trip))
    return runs


def build_network(data):
    if not isinstance(data, dict):
        raise InputError("the file must hold one JSON object")
    min_transfer = data.get("min_transfer_min", DEFAULT_MIN_TRANSFER_MIN)
    if not is_int(min_transfer) or min_transfer < 0:
        raise InputError("min_transfer_min must be a whole number of minutes, 0 or more")
    net = Network()
    net.min_transfer = 60 * min_transfer
    load_stops(net, data.get("stops"))
    runs = load_routes(net, data.get("routes", []))
    for route_id, indexes, times in runs:
        trip = len(net.trip_route)
        net.trip_route.append(route_id)
        for k in range(len(indexes) - 1):
            net.conns.append((times[k], times[k + 1], indexes[k], indexes[k + 1], trip))
    net.conns.sort(key=lambda c: c[0])
    net.conn_deps = [c[0] for c in net.conns]
    return net


def load_query(data, net):
    query = data.get("query")
    if not isinstance(query, dict):
        raise InputError("query must be an object with from, to and depart")
    for key in ("from", "to", "depart"):
        if key not in query:
            raise InputError(f"query is missing {key}")
    depart = parse_time(query["depart"], "query depart")
    for key in ("from", "to"):
        if not isinstance(query[key], str):
            raise InputError(f"query {key} must be a stop id string")
    return query["from"], query["to"], depart


def plan(net, src, dst, depart):
    """Return (arrival seconds, legs) or None. A leg is (route, board stop, board time,
    alight stop, alight time) with stop indexes."""
    if src == dst:
        return depart, []
    stop_count = len(net.stop_ids)
    trip_count = len(net.trip_route)
    tau = [INF] * stop_count            # earliest time a new run can be boarded here
    tau_label = [None] * stop_count     # (trip alighted, stop, arrival) behind tau, None at start
    tau[src] = depart
    boarded = [None] * trip_count       # (board time, board stop, label behind the board)
    best = INF
    best_trip = None
    conns = net.conns
    min_transfer = net.min_transfer
    for i in range(bisect.bisect_left(net.conn_deps, depart), len(conns)):
        dep, arr, frm, to, trip = conns[i]
        if dep >= best:
            break
        if boarded[trip] is None:
            if tau[frm] > dep:
                continue
            boarded[trip] = (dep, frm, tau_label[frm])
        if to == dst and arr < best:
            best = arr
            best_trip = trip
        if arr + min_transfer < tau[to]:
            tau[to] = arr + min_transfer
            tau_label[to] = (trip, to, arr)
    if best_trip is None:
        return None
    legs = []
    trip, alight_stop, alight_time = best_trip, dst, best
    while True:
        board_time, board_stop, label = boarded[trip]
        legs.append((net.trip_route[trip], board_stop, board_time, alight_stop, alight_time))
        if label is None:
            break
        trip, alight_stop, alight_time = label
    legs.reverse()
    return best, legs


def render(net, src, dst, depart, arrival, legs):
    lines = [f"depart {format_time(depart)} from {net.stop_ids[src]}"]
    for route, board_stop, board_time, alight_stop, alight_time in legs:
        lines.append(f"board {route} at {net.stop_ids[board_stop]} {format_time(board_time)}")
        lines.append(f"alight {route} at {net.stop_ids[alight_stop]} {format_time(alight_time)}")
    lines.append(f"arrive {net.stop_ids[dst]} {format_time(arrival)}")
    return "\n".join(lines) + "\n"


def run(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as err:
        if isinstance(err, OSError):
            print(f"error: cannot read {path}: {err.strerror or err}", file=sys.stderr)
        else:
            print(f"error: {path} is not valid JSON: {err}", file=sys.stderr)
        return 2
    try:
        net = build_network(data)
        src_id, dst_id, depart = load_query(data, net)
    except InputError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    for stop_id in (src_id, dst_id):
        if stop_id not in net.stop_index:
            print(f"no journey: unknown stop {stop_id}", file=sys.stderr)
            return 1
    src = net.stop_index[src_id]
    dst = net.stop_index[dst_id]
    result = plan(net, src, dst, depart)
    if result is None:
        minutes = net.min_transfer // 60
        print(
            f"no journey: no bus sequence takes you from {src_id} to {dst_id} "
            f"after {format_time(depart)}, allowing {minutes} minutes to change buses",
            file=sys.stderr,
        )
        return 1
    arrival, legs = result
    sys.stdout.write(render(net, src, dst, depart, arrival, legs))
    return 0


def main(argv):
    if len(argv) != 2:
        print("error: usage: python3 planner.py FILE", file=sys.stderr)
        return 2
    return run(argv[1])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
