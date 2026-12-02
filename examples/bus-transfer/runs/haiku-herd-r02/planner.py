#!/usr/bin/env python3
"""Earliest-arrival journey planner for city bus networks.

Usage: python3 planner.py NETWORK.json START DEST TIME [--json] [--min-change MIN]

Network file (JSON):
  {"stops": [{"id": "A", "name": "Alpha"}, ...],
   "routes": [{"id": "R1", "stops": ["A", "B"],
               "trips": [{"id": "t1", "times": ["08:00", "08:10"]}]}, ...]}
  times: one entry per route stop, "H:MM", "HH:MM" or "HH:MM[:SS]" (hours may
  exceed 23), or null where the trip skips that stop.

Algorithm: connection scan. Each pair of consecutive timetable entries of a
trip is a connection. Connections are scanned once in departure order; a trip
is boarded at the first connection that can be caught and then ridden for free.
"""
import json
import math
import re
import sys

DEFAULT_MIN_CHANGE = 180  # seconds
MIN_CHANGE_FLOOR = 180    # seconds (3 minutes)
USAGE = "usage: planner.py NETWORK.json START DEST TIME [--json] [--min-change MIN]"
TIME_RE = re.compile(r"([0-9]+):([0-5][0-9])(?::([0-5][0-9]))?")


class Refuse(Exception):
    """Bad input: one line on stderr, exit 2."""


def _text(value):
    return isinstance(value, str) and value.strip() != ""


def parse_time(value, where):
    match = TIME_RE.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise Refuse(f"bad time {value!r} in {where}: use H:MM, HH:MM or HH:MM:SS")
    return int(match.group(1)) * 3600 + int(match.group(2)) * 60 + int(match.group(3) or 0)


def fmt_time(seconds):
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    text = f"{hours:02d}:{minutes:02d}"
    return text + (f":{secs:02d}" if secs else "")


def fmt_wait(seconds):
    minutes, secs = divmod(seconds, 60)
    if secs == 0:
        return f"{minutes} min"
    return f"{minutes} min {secs} s"


def build_network(data):
    """Validate the parsed JSON and return the network used by find_journey."""
    if not isinstance(data, dict):
        raise Refuse("network file must hold a JSON object with 'stops' and 'routes'")
    stops_raw, routes_raw = data.get("stops"), data.get("routes")
    if not isinstance(stops_raw, list):
        raise Refuse("network file needs a 'stops' list")
    if not isinstance(routes_raw, list):
        raise Refuse("network file needs a 'routes' list")
    names = {}
    for i, stop in enumerate(stops_raw):
        if not isinstance(stop, dict):
            raise Refuse(f"stop #{i} is not an object with 'id' and 'name'")
        sid, name = stop.get("id"), stop.get("name")
        if not _text(sid):
            raise Refuse(f"stop #{i} needs a non-empty text 'id'")
        if not _text(name):
            raise Refuse(f"stop {sid!r} needs a non-empty text 'name'")
        if sid in names:
            raise Refuse(f"stop id {sid!r} is given more than once")
        names[sid] = name
    trips = []  # (route id, trip id, route stop ids, seconds or None per stop)
    route_ids = set()
    for i, route in enumerate(routes_raw):
        if not isinstance(route, dict):
            raise Refuse(f"route #{i} is not an object with 'id', 'stops' and 'trips'")
        rid = route.get("id")
        if not _text(rid):
            raise Refuse(f"route #{i} needs a non-empty text 'id'")
        if rid in route_ids:
            raise Refuse(f"route id {rid!r} is given more than once")
        route_ids.add(rid)
        rstops = route.get("stops")
        if not isinstance(rstops, list):
            raise Refuse(f"route {rid!r} needs a 'stops' list")
        for sid in rstops:
            if not _text(sid) or sid not in names:
                raise Refuse(f"route {rid!r} names unknown stop {sid!r}")
        trip_list = route.get("trips")
        if not isinstance(trip_list, list):
            raise Refuse(f"route {rid!r} needs a 'trips' list")
        seen = set()
        for trip in trip_list:
            if not isinstance(trip, dict):
                raise Refuse(f"a trip of route {rid!r} is not an object")
            tid = trip.get("id")
            if not _text(tid):
                raise Refuse(f"a trip of route {rid!r} needs a non-empty text 'id'")
            where = f"trip {tid!r} of route {rid!r}"
            if tid in seen:
                raise Refuse(f"trip id {tid!r} of route {rid!r} is given more than once")
            seen.add(tid)
            times = trip.get("times")
            if not isinstance(times, list) or len(times) != len(rstops):
                raise Refuse(f"{where} needs one time per stop of the route ({len(rstops)})")
            secs = [None if value is None else parse_time(value, where) for value in times]
            last = None
            for value in secs:
                if value is None:
                    continue
                if last is not None and value < last:
                    raise Refuse(f"{where} goes back in time")
                last = value
            trips.append((rid, tid, rstops, secs))
    return {"names": names, "trips": trips}


def connections(net):
    """Every consecutive pair of served stops of a trip, sorted by departure."""
    conns = []
    for k, (_, _, rstops, secs) in enumerate(net["trips"]):
        seq = [(rstops[i], secs[i]) for i in range(len(rstops)) if secs[i] is not None]
        for j in range(len(seq) - 1):
            (a, dep), (b, arr) = seq[j], seq[j + 1]
            conns.append((dep, arr, k, j, a, b))
    conns.sort()
    return conns


def find_journey(net, start, dest, dep, min_change):
    """Earliest-arrival journey as a dict of ints, or None when none exists."""
    if start == dest:
        return {"departure": dep, "arrival": dep, "legs": []}
    trips = net["trips"]
    board = {}  # trip index -> record of the boarding (stop, time, previous arrival, changes)
    label = {}  # stop -> best arrival (earliest, then fewest changes)
    for dep_t, arr_t, k, _j, a, b in connections(net):
        best = label.get(dest)
        if best is not None and dep_t > best["arr"]:
            break
        rec = board.get(k)
        if rec is None:
            if a == start:
                if dep_t < dep:
                    continue
                rec = {"stop": a, "time": dep_t, "prev": None, "changes": 0}
            else:
                prev = label.get(a)
                if prev is None or dep_t < prev["arr"] + min_change:
                    continue
                rec = {"stop": a, "time": dep_t, "prev": prev, "changes": prev["changes"] + 1}
            board[k] = rec
        new = {"arr": arr_t, "changes": rec["changes"], "stop": b, "rec": rec, "trip": k}
        cur = label.get(b)
        if cur is None or (arr_t, rec["changes"]) < (cur["arr"], cur["changes"]):
            label[b] = new
    final = label.get(dest)
    if final is None:
        return None
    legs = []
    lab = final
    while lab is not None:
        rec = lab["rec"]
        rid, tid = trips[lab["trip"]][0], trips[lab["trip"]][1]
        legs.append({"route": rid, "trip": tid, "from": rec["stop"], "board": rec["time"],
                     "to": lab["stop"], "alight": lab["arr"]})
        lab = rec["prev"]
    legs.reverse()
    return {"departure": legs[0]["board"], "arrival": legs[-1]["alight"], "legs": legs}


def no_journey_reason(net, start, dest, dep, min_change):
    def calls(stop, after):
        for _, _, rstops, secs in net["trips"]:
            for sid, value in zip(rstops, secs):
                if sid == stop and value is not None and (after is None or value >= after):
                    return True
        return False

    if not calls(dest, None):
        return f"no bus serves {dest}"
    if not calls(start, dep):
        return f"no bus leaves {start} at or after {fmt_time(dep)}"
    if find_journey(net, start, dest, dep, 0) is not None:
        return f"the only connections need a change shorter than {fmt_wait(min_change)}"
    return f"no connection from {start} reaches {dest} after {fmt_time(dep)}"


def resolve_stop(net, value, role):
    if value in net["names"]:
        return value
    matches = [sid for sid, name in net["names"].items() if name == value]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise Refuse(f"unknown {role} stop {value!r}: no stop has this id or name")
    raise Refuse(f"ambiguous {role} stop name {value!r}: {len(matches)} stops have it, use the stop id")


def parse_min_change(text):
    try:
        minutes = float(text)
    except (TypeError, ValueError):
        raise Refuse(f"--min-change must be a number of minutes, got {text!r}")
    if not math.isfinite(minutes) or minutes < MIN_CHANGE_FLOOR / 60:
        raise Refuse(f"--min-change must be at least 3 minutes, got {text!r}")
    return int(round(minutes * 60))


def parse_args(argv):
    pos, as_json, min_change = [], False, DEFAULT_MIN_CHANGE
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--json":
            as_json = True
        elif arg == "--min-change":
            if i + 1 >= len(argv):
                raise Refuse("--min-change needs a value in minutes")
            i += 1
            min_change = parse_min_change(argv[i])
        elif arg.startswith("--min-change="):
            min_change = parse_min_change(arg.split("=", 1)[1])
        elif arg.startswith("--"):
            raise Refuse(f"unknown option {arg!r}; {USAGE}")
        else:
            pos.append(arg)
        i += 1
    if len(pos) != 4:
        raise Refuse(USAGE)
    return pos, as_json, min_change


def load_network(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as exc:
        raise Refuse(f"cannot read network file {path}: {exc.strerror or exc}")
    except ValueError as exc:
        raise Refuse(f"network file {path} is not valid JSON: {exc}")
    return build_network(data)


def journey_lines(res, start, dest):
    if not res["legs"]:
        return [f"Already at destination: {start} at {fmt_time(res['departure'])}"]
    legs = res["legs"]
    lines = [f"Depart {start} at {fmt_time(legs[0]['board'])}"]
    for i, leg in enumerate(legs):
        lines.append(f"Take {leg['route']} from {leg['from']} at {fmt_time(leg['board'])} "
                     f"to {leg['to']} at {fmt_time(leg['alight'])}")
        if i + 1 < len(legs):
            wait = legs[i + 1]["board"] - leg["alight"]
            lines.append(f"Change at {leg['to']} (wait {fmt_wait(wait)})")
    lines.append(f"Arrive {dest} at {fmt_time(res['arrival'])}")
    return lines


def journey_json(res):
    return {
        "found": True,
        "departure": fmt_time(res["departure"]),
        "arrival": fmt_time(res["arrival"]),
        "legs": [{"route": leg["route"], "trip": leg["trip"], "from": leg["from"],
                  "board": fmt_time(leg["board"]), "to": leg["to"],
                  "alight": fmt_time(leg["alight"])} for leg in res["legs"]],
    }


def run(argv):
    (path, start_arg, dest_arg, time_arg), as_json, min_change = parse_args(argv)
    dep = parse_time(time_arg, "departure time")
    net = load_network(path)
    start = resolve_stop(net, start_arg, "start")
    dest = resolve_stop(net, dest_arg, "destination")
    res = find_journey(net, start, dest, dep, min_change)
    if res is None:
        reason = no_journey_reason(net, start, dest, dep, min_change)
        if as_json:
            print(json.dumps({"found": False, "reason": reason}, separators=(",", ":")))
        else:
            print(f"No journey possible from {start} to {dest} departing {fmt_time(dep)}")
            print(f"Reason: {reason}")
        return 3
    if as_json:
        print(json.dumps(journey_json(res), separators=(",", ":")))
    else:
        for line in journey_lines(res, start, dest):
            print(line)
    return 0


def main(argv=None):
    try:
        return run(sys.argv[1:] if argv is None else argv)
    except Refuse as exc:
        print(f"error: {str(exc).replace(chr(10), ' ')}", file=sys.stderr)
        return 2
    except Exception as exc:  # one line, never a traceback
        print(f"error: {type(exc).__name__}: {str(exc).replace(chr(10), ' ')}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
