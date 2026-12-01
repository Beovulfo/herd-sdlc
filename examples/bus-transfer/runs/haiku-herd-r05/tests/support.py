"""Shared test helpers: model networks, a brute-force reference, and an output re-checker.

The brute force and the re-checker deliberately share no code with planner/search.py.
"""

import os
import random
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from planner.feed import fmt_clock  # noqa: E402

MIN_CHANGE = 180
WEEK = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
CAL_WK = ((True,) * 5 + (False, False), 20261201, 20261231)
CAL_WE = ((False,) * 5 + (True, True), 20261201, 20261231)


def model(stops, trips, calendar=None):
    """stops: {id: name}; trips: [(trip_id, route, service, [(stop, arr, dep), ...])]."""
    return {"stops": stops, "trips": trips, "calendar": calendar}


def runs(m, service, date):
    """Independent calendar rule: None date or no calendar means every trip runs."""
    if m["calendar"] is None or date is None:
        return True
    flags, start, end = m["calendar"][service]
    ymd = date.year * 10000 + date.month * 100 + date.day
    return start <= ymd <= end and flags[date.weekday()]


def brute(m, src, dst, depart, date=None):
    """Earliest arrival by fixpoint iteration: no priority queue, no shared code. None if no journey."""
    if src == dst:
        return depart
    trips = [t for t in m["trips"] if runs(m, t[2], date)]
    ready = {src: depart}  # earliest time a boarding is allowed at each stop
    best = None
    changed = True
    while changed:
        changed = False
        for _, _, _, stops in trips:
            j = next((k for k, (s, _, d) in enumerate(stops) if s in ready and d >= ready[s]), None)
            if j is None:
                continue
            for k in range(j + 1, len(stops)):
                s, a, _ = stops[k]
                if s == dst and (best is None or a < best):
                    best = a
                if a + MIN_CHANGE < ready.get(s, 1 << 60):
                    ready[s] = a + MIN_CHANGE
                    changed = True
    return best


def random_model(rng, n_stops=6, n_trips=8, loops=True, overnight=False, islands=False,
                 twins=False, services=False):
    stops = {f"S{i}": f"Stop {i}" for i in range(n_stops)}
    ids = list(stops)
    trips = []
    for t in range(n_trips):
        pool = ids
        if islands:
            pool = ids[: n_stops // 2] if t % 2 == 0 else ids[n_stops // 2:]
            if not pool:
                pool = ids
        length = rng.randint(2, 5)
        if loops:
            seq = [rng.choice(pool) for _ in range(length)]
        else:
            seq = rng.sample(pool, min(length, len(pool)))
        base = rng.randrange(0, 40) * 15 * 60
        if overnight and rng.random() < 0.5:
            base += 23 * 3600
        cur = base
        rows = []
        for s in seq:
            arr = cur
            dep = arr + rng.choice([0, 60])
            rows.append((s, arr, dep))
            cur = dep + rng.randint(1, 6) * 60
        service = rng.choice(["WK", "WE"]) if services else "ALL"
        trips.append((f"T{t}", f"R{t % 3}", service, rows))
        if twins and rng.random() < 0.4:
            trips.append((f"T{t}b", f"R{(t + 1) % 3}", service, list(rows)))
    calendar = {"WK": CAL_WK, "WE": CAL_WE} if services else None
    if not services:
        trips = [(a, b, "ALL", c) for a, b, _, c in trips]
    return model(stops, trips, calendar)


def random_query(rng, m, overnight=False):
    ids = list(m["stops"])
    src = rng.choice(ids)
    dst = rng.choice(ids)
    depart = rng.randrange(0, 600) * 60
    if overnight and rng.random() < 0.3:
        depart = 23 * 3600 + rng.randrange(0, 60) * 60
    date = rng.choice(["2026-12-01", "2026-12-05", "2027-01-02"]) if m["calendar"] else None
    return src, dst, depart, date


def date_of(text):
    import datetime
    return None if text is None else datetime.date.fromisoformat(text)


def bundle_text(m, src=None, dst=None, depart=None, date=None):
    out = ["[stops]", "stop_id,stop_name"] + [f"{k},{v}" for k, v in m["stops"].items()]
    routes = sorted({t[1] for t in m["trips"]})
    out += ["", "[routes]", "route_id,route_short_name"] + [f"{r},{r}" for r in routes]
    out += ["", "[trips]", "route_id,service_id,trip_id"] + [f"{r},{s},{tid}" for tid, r, s, _ in m["trips"]]
    out += ["", "[stop_times]", "trip_id,stop_sequence,stop_id,arrival_time,departure_time"]
    for tid, _, _, rows in m["trips"]:
        for k, (s, a, d) in enumerate(rows, start=1):
            out.append(f"{tid},{k},{s},{fmt_clock(a)},{fmt_clock(d)}")
    if m["calendar"] is not None:
        out += ["", "[calendar]", "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date"]
        for sid, (flags, start, end) in m["calendar"].items():
            out.append(",".join([sid] + ["1" if f else "0" for f in flags] + [str(start), str(end)]))
    if src is not None:
        out += ["", "[query]", "key,value", f"from,{src}", f"to,{dst}", f"depart,{fmt_clock(depart)}"]
        if date:
            out.append(f"date,{date}")
    return "\n".join(out) + "\n"


def write_feed_dir(m, folder):
    os.makedirs(folder, exist_ok=True)
    text = bundle_text(m)
    parts = {}
    current = None
    for line in text.splitlines():
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1]
            parts[current] = []
        elif line and current:
            parts[current].append(line)
    for name in ("stops", "routes", "trips", "stop_times", "calendar"):
        if name in parts:
            with open(os.path.join(folder, name + ".txt"), "w", encoding="utf-8") as f:
                f.write("\n".join(parts[name]) + "\n")
    return folder


def cli(*args):
    return subprocess.run([sys.executable, "-m", "planner", *args], cwd=ROOT,
                          capture_output=True, text=True)


_LEG = re.compile(r"LEG route=(\S+) trip=(\S+) board=(\S+)@(\S+) alight=(\S+)@(\S+)")
_CHG = re.compile(r"CHANGE stop=(\S+) arrive=(\S+) depart=(\S+)")


def clock(text):
    h, m, s = (int(x) for x in text.split(":"))
    return h * 3600 + m * 60 + s


def recount(text, m, src, dst, depart, date=None):
    """Check printed output against the model timetable, using only the printed lines and the model.

    Returns the arrival in seconds. Fails with AssertionError on any inconsistency.
    """
    if isinstance(date, str):
        date = date_of(date)
    lines = [x for x in text.strip().split("\n") if x]
    assert lines[0].startswith("ARRIVE "), lines[0]
    arrive = clock(lines[0][len("ARRIVE "):])
    trips = {t[0]: t for t in m["trips"] if runs(m, t[2], date)}
    legs, changes = [], []
    for line in lines[1:]:
        if line.startswith("LEG "):
            g = _LEG.fullmatch(line)
            assert g, line
            legs.append(g.groups())
        elif line.startswith("CHANGE "):
            g = _CHG.fullmatch(line)
            assert g, line
            changes.append(g.groups())
        else:
            raise AssertionError("unknown line: " + line)
    if not legs:
        assert src == dst and arrive == depart, text
        return arrive
    assert len(changes) == len(legs) - 1, text
    for route, tid, bstop, btime, astop, atime in legs:
        assert tid in trips, f"unknown trip {tid}"
        _, r, _, rows = trips[tid]
        assert r == route, f"route of {tid} is {r}, not {route}"
        bt, at = clock(btime), clock(atime)
        ok = any(rows[j][0] == bstop and rows[j][2] == bt and rows[k][0] == astop and rows[k][1] == at
                 for j in range(len(rows)) for k in range(j + 1, len(rows)))
        assert ok, f"leg {tid} {bstop}@{btime} -> {astop}@{atime} is not on the timetable"
    assert legs[0][2] == src, "first leg must board at the start stop"
    assert legs[0][3] and clock(legs[0][3]) >= depart, "first boarding before departure"
    assert legs[-1][4] == dst, "last leg must alight at the destination"
    assert clock(legs[-1][5]) == arrive, "ARRIVE must equal the last alighting"
    for i, (cstop, carr, cdep) in enumerate(changes):
        prev, nxt = legs[i], legs[i + 1]
        assert cstop == prev[4] == nxt[2], "change stop must match both legs"
        assert clock(carr) == clock(prev[5]), "change arrival must be the alighting time"
        assert clock(cdep) == clock(nxt[3]), "change departure must be the boarding time"
        assert clock(cdep) - clock(carr) >= MIN_CHANGE, f"change under {MIN_CHANGE} s"
        assert prev[1] != nxt[1], "a change must be to a different trip"
    return arrive


def planner_query(m, src, dst, depart, date=None):
    """Run the planner in-process; returns rendered text, or None for no journey."""
    from planner.feed import build
    from planner.search import NoJourney, Planner, render
    feed = build(_tables(m, src, dst))
    try:
        j = Planner(feed, date_of(date)).query(src, dst, depart)
    except NoJourney:
        return None
    return render(j)


def _tables(m, src, dst):
    text = bundle_text(m)
    parts, current = {}, None
    for line in text.splitlines():
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1]
            parts[current] = []
        elif line.strip() and current:
            parts[current].append(line)
    tables = {k: "\n".join(v) for k, v in parts.items()}
    tables.pop("query", None)
    return {k: v for k, v in tables.items()}
