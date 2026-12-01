#!/usr/bin/env python3
"""Earliest-arrival journey planner for a bus network (standard library only).

Usage: python3 planner.py FEED --from STOP --to STOP --depart TIME [--min-change MINUTES] [--json]

The feed is one JSON file; the format is in .herd/tasks/journey-planner/SPEC.md.
The search is a Connection Scan: every bus hop is scanned once in departure order.
Times are integer seconds from 00:00 of the service day; days past the first are
shown with a "+Nd" suffix.
"""
import argparse
import json
import math
import re
import sys

DAY = 86400
TIME_RE = re.compile(r"(\d{1,3}):([0-5]\d)(?::([0-5]\d))?")
INF = float("inf")


class PlannerError(Exception):
    """A refusal: printed as one line on stderr, exit 1."""


# ---------- times and numbers ----------
def parse_time(text):
    """"H:MM", "HH:MM" or "HH:MM:SS" -> seconds from 00:00. Hours may exceed 23."""
    if not isinstance(text, str):
        raise PlannerError("time must be text such as 08:30, got %r" % (text,))
    m = TIME_RE.fullmatch(text)
    if m is None:
        raise PlannerError("bad time %r: use H:MM, HH:MM or HH:MM:SS" % text)
    h, mi, s = m.group(1), m.group(2), m.group(3)
    return int(h) * 3600 + int(mi) * 60 + int(s or 0)


def fmt_clock(secs):
    """Seconds -> "HH:MM" (":SS" only when seconds are not zero) with "+Nd" for later days."""
    day, rem = divmod(int(secs), DAY)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    text = "%02d:%02d" % (h, m) + (":%02d" % s if s else "")
    return text + ("+%dd" % day if day else "")


def minutes_value(secs):
    """Seconds -> minutes after 00:00 of the service day (int when whole)."""
    return secs // 60 if secs % 60 == 0 else secs / 60


def fmt_minutes(secs):
    value = minutes_value(secs)
    if isinstance(value, int):
        return str(value)
    return ("%.2f" % value).rstrip("0").rstrip(".")


def parse_min_change(text):
    try:
        value = float(text)
    except ValueError:
        raise PlannerError("--min-change must be a number of minutes, got %r" % (text,))
    if not math.isfinite(value) or value < 0:
        raise PlannerError("--min-change must be zero or more minutes, got %r" % (text,))
    return int(round(value * 60))


# ---------- feed ----------
def load_feed(path):
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        raise PlannerError("cannot read feed %s: %s" % (path, e.strerror or e))
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise PlannerError("feed %s is not UTF-8 text" % path)
    try:
        return json.loads(text)
    except ValueError as e:
        raise PlannerError("feed %s is not valid JSON: %s" % (path, e))


def _wrap(t, prev, where):
    """A time earlier than the one before it is on the next day (once only)."""
    if prev is not None and t < prev:
        t += DAY
        if t < prev:
            raise PlannerError("%s: times go backwards by more than a day" % where)
    return t


def _parse_trip(entries, where):
    arrs, deps = [], []
    prev = None
    for k, e in enumerate(entries):
        if isinstance(e, str):
            a_txt = d_txt = e
        elif isinstance(e, dict) and e and set(e) <= {"arrive", "depart"}:
            a_txt = e.get("arrive", e.get("depart"))
            d_txt = e.get("depart", e.get("arrive"))
        else:
            raise PlannerError("%s: stop %d needs a time text or {\"arrive\", \"depart\"}" % (where, k))
        a = _wrap(parse_time(a_txt), prev, where)
        prev = a
        d = _wrap(parse_time(d_txt), prev, where)
        prev = d
        arrs.append(a)
        deps.append(d)
    return tuple(arrs), tuple(deps)


def build_network(data):
    """Validate the whole feed. Returns (names, trips).

    names: stop id -> name (or None). trips: list of (route id, stop ids, arrival secs, departure secs).
    """
    if not isinstance(data, dict):
        raise PlannerError("feed must be a JSON object with 'stops' and 'routes'")
    for key in ("stops", "routes"):
        if key not in data:
            raise PlannerError("feed has no '%s' list" % key)
        if not isinstance(data[key], list):
            raise PlannerError("feed '%s' must be a list" % key)

    names = {}
    for n, s in enumerate(data["stops"]):
        where = "stop %d" % n
        if not isinstance(s, dict):
            raise PlannerError("%s is not an object" % where)
        sid = s.get("id")
        if not isinstance(sid, str) or sid == "":
            raise PlannerError("%s needs a text 'id'" % where)
        name = s.get("name")
        if name is not None and not isinstance(name, str):
            raise PlannerError("%s: 'name' must be text" % where)
        if sid in names:
            if names[sid] != name:
                raise PlannerError("stop id %r is given twice with different data" % sid)
            continue
        names[sid] = name

    routes = {}
    trips = []
    for n, r in enumerate(data["routes"]):
        where = "route %d" % n
        if not isinstance(r, dict):
            raise PlannerError("%s is not an object" % where)
        rid = r.get("id")
        if not isinstance(rid, str) or rid == "":
            raise PlannerError("%s needs a text 'id'" % where)
        where = "route %s" % rid
        rstops = r.get("stops")
        if not isinstance(rstops, list):
            raise PlannerError("%s: 'stops' must be a list" % where)
        for sid in rstops:
            if not isinstance(sid, str) or sid not in names:
                raise PlannerError("%s uses unknown stop %r" % (where, sid))
        rtrips = r.get("trips")
        if not isinstance(rtrips, list):
            raise PlannerError("%s: 'trips' must be a list" % where)
        parsed = []
        for ti, tr in enumerate(rtrips):
            if not isinstance(tr, list) or len(tr) != len(rstops):
                raise PlannerError("%s: trip %d needs one time per stop (%d)" % (where, ti, len(rstops)))
            parsed.append(_parse_trip(tr, "%s trip %d" % (where, ti)))
        key = (tuple(rstops), tuple(parsed))
        if rid in routes:
            if routes[rid] != key:
                raise PlannerError("route id %r is given twice with different data" % rid)
            continue
        routes[rid] = key
        stops_t = tuple(rstops)
        for arrs, deps in parsed:
            trips.append((rid, stops_t, arrs, deps))
    return names, trips


def resolve(names, text):
    """A stop id, or a stop name that only one stop has."""
    if text in names:
        return text
    matches = [sid for sid, nm in names.items() if nm == text]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise PlannerError("unknown stop %r: no stop has this id or name" % text)
    raise PlannerError("stop name %r belongs to %d stops: use the stop id" % (text, len(matches)))


# ---------- search ----------
def earliest_journey(trips, origin, dest, depart, mc):
    """Earliest arrival from origin to dest leaving at or after depart, changes at least mc seconds apart.

    Returns None when no journey exists, else (arrival secs, legs). Each leg is a record
    (stop, arrival, route, trip index, board stop, board time, board record); the record of
    the boarding stop is the previous leg, so following them gives the journey.
    """
    if origin == dest:
        return depart, []

    conns = []
    for k, (_rid, stops, _arrs, deps) in enumerate(trips):
        for i in range(len(stops) - 1):
            if deps[i] >= depart:
                conns.append((deps[i], k, i))
    conns.sort()

    ea = {origin: depart - mc}   # earliest arrival usable for boarding (boarding needs arrival + mc)
    ea_rec = {origin: (origin, depart, None, None, None, None, None)}
    boarded = {}                 # trip index -> (position, board stop, board time, board record)

    def scan(k, i):
        rid, stops, arrs, deps = trips[k]
        f, t = stops[i], stops[i + 1]
        d, a = deps[i], arrs[i + 1]
        changed = False
        b = boarded.get(k)
        if b is not None and b[0] <= i:
            info = b                       # already on this bus: no change time
        else:
            e = ea.get(f)
            if e is None or e + mc > d:
                return False
            rec_f = ea_rec[f]
            if rec_f[3] == k:              # reached f on this same bus: not a new boarding
                return False
            info = (i, f, d, rec_f)
            boarded[k] = info
            changed = True
        if t not in ea or a < ea[t]:
            ea[t] = a
            ea_rec[t] = (t, a, rid, k, info[1], info[2], info[3])
            changed = True
        return changed

    # Equal departure times with zero change time can depend on each other: repeat such a group.
    repeat = mc == 0
    n = len(conns)
    p = 0
    while p < n:
        d = conns[p][0]
        if d >= ea.get(dest, INF):
            break
        q = p
        while q < n and conns[q][0] == d:
            q += 1
        while True:
            changed = False
            for idx in range(p, q):
                _d, k, i = conns[idx]
                if scan(k, i):
                    changed = True
            if not (repeat and changed):
                break
        p = q

    if dest not in ea:
        return None
    arrival = ea[dest]
    rec = ea_rec[dest]
    legs = []
    while rec[2] is not None:
        legs.append(rec)
        rec = rec[6]
    legs.reverse()
    return arrival, legs


def journey_legs(legs):
    """Records -> plain leg dicts with stop ids and seconds."""
    out = []
    for rec in legs:
        stop, arr, rid, _k, bstop, bdep, _brec = rec
        out.append({"route": rid, "from": bstop, "to": stop, "depart": bdep, "arrive": arr})
    return out


# ---------- output ----------
def render_text(origin, dest, depart, result, names):
    """Stops are shown by name when they have one, else by id."""
    arrival, legs = result
    if not legs and origin == dest:
        return "Already at %s, arriving %s" % (_disp(names, origin), fmt_clock(depart))
    lines = ["Journey from %s to %s, leaving %s, arriving %s"
             % (_disp(names, origin), _disp(names, dest), fmt_clock(depart), fmt_clock(arrival))]
    legs = journey_legs(legs)
    for idx, leg in enumerate(legs):
        if idx:
            wait = leg["depart"] - legs[idx - 1]["arrive"]
            lines.append("Change at %s (%s min)" % (_disp(names, leg["from"]), fmt_minutes(wait)))
        lines.append("Take %s: %s %s -> %s %s" % (
            leg["route"], _disp(names, leg["from"]), fmt_clock(leg["depart"]),
            _disp(names, leg["to"]), fmt_clock(leg["arrive"])))
    return "\n".join(lines)


def render_json(origin, dest, depart, result):
    if result is None:
        return {"found": False,
                "message": "No journey possible from %s to %s leaving %s" % (origin, dest, fmt_clock(depart))}
    arrival, legs = result
    return {
        "found": True,
        "arrival_minutes": minutes_value(arrival),
        "arrival": fmt_clock(arrival),
        "legs": [{"route": leg["route"], "from": leg["from"], "to": leg["to"],
                  "depart_minutes": minutes_value(leg["depart"]),
                  "arrive_minutes": minutes_value(leg["arrive"])} for leg in journey_legs(legs)],
    }


# ---------- command line ----------
class _Parser(argparse.ArgumentParser):
    def error(self, message):
        sys.stderr.write("planner: error: %s\n" % message)
        raise SystemExit(1)


def main(argv=None):
    parser = _Parser(description="Earliest-arrival bus journey from a feed of stops, routes and timetables.")
    parser.add_argument("feed", help="JSON feed file")
    parser.add_argument("--from", dest="origin", required=True, help="start stop id or unique name")
    parser.add_argument("--to", dest="dest", required=True, help="destination stop id or unique name")
    parser.add_argument("--depart", required=True, help="departure time, e.g. 08:30")
    parser.add_argument("--min-change", default="3", help="minimum change time in minutes (default 3)")
    parser.add_argument("--json", action="store_true", help="print one JSON object")
    args = parser.parse_args(argv)
    try:
        mc = parse_min_change(args.min_change)
        depart = parse_time(args.depart)
        data = load_feed(args.feed)
        names, trips = build_network(data)
        origin = resolve(names, args.origin)
        dest = resolve(names, args.dest)
        result = earliest_journey(trips, origin, dest, depart, mc)
    except PlannerError as e:
        sys.stderr.write("planner: error: %s\n" % e)
        return 1
    except Exception as e:  # never show a traceback to the user
        sys.stderr.write("planner: error: could not plan the journey: %s\n" % e)
        return 1
    if args.json:
        out = json.dumps(render_json(origin, dest, depart, result))
    elif result is None:
        out = "No journey possible from %s to %s leaving %s" % (
            _disp(names, origin), _disp(names, dest), fmt_clock(depart))
    else:
        out = render_text(origin, dest, depart, result, names)
    sys.stdout.write(out + "\n")
    return 0


def _disp(names, sid):
    return names.get(sid) or sid


if __name__ == "__main__":
    sys.exit(main())
