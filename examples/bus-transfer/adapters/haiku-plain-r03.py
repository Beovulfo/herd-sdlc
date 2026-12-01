"""Benchmark adapter for run bus-haiku-plain-r03: a Python package reading a GTFS feed folder."""
import csv
import sys
from datetime import date
from pathlib import Path

DATE = date(2026, 12, 1)
DAY = 86400


def _clock(m):
    return f"{m // 60:02d}:{m % 60:02d}:00"


def _table(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def _feed(d, canon, every_day=False):
    d.mkdir(parents=True, exist_ok=True)
    _table(d / "stops.txt", ["stop_id", "stop_name"], canon["stops"])
    _table(d / "routes.txt", ["route_id", "route_short_name"],
           [[r, r] for r in sorted({t["route"] for t in canon["trips"]})])
    _table(d / "trips.txt", ["route_id", "service_id", "trip_id"],
           [[t["route"], "S", t["id"]] for t in canon["trips"]])
    _table(d / "stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
           [[t["id"], _clock(a), _clock(b), s, i]
            for t in canon["trips"] for i, (s, a, b) in enumerate(t["times"], 1)])
    if every_day:  # the CLI takes a bare HH:MM as "today"
        _table(d / "calendar.txt",
               ["service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
                "start_date", "end_date"], [["S", 1, 1, 1, 1, 1, 1, 1, "20000101", "20991231"]])
    else:  # one service day only, so nothing wraps to the neighbouring days
        _table(d / "calendar_dates.txt", ["service_id", "date", "exception_type"],
               [["S", DATE.strftime("%Y%m%d"), 1]])
    return d


def _minutes(seconds):
    # a time that is not a whole minute stays a float, so the scorer sees it
    return seconds // 60 if seconds % 60 == 0 else seconds / 60


def worker(project: Path, canon: dict) -> dict:
    import tempfile
    sys.path.insert(0, str(project))
    from busplanner import Ride, load_feed, plan

    with tempfile.TemporaryDirectory() as t:
        tt = load_feed(str(_feed(Path(t), canon)))
    answers = []
    for q in canon["queries"]:
        # horizon 48 h: the default 24 h could cut off buses timed past midnight
        j = plan(tt, [tt.stop_index[q["from"]]], [tt.stop_index[q["to"]]], depart=q["depart"] * 60,
                 day=DATE, min_change=canon["min_change"] * 60, horizon=2 * DAY)
        if j is None:
            answers.append({"found": False})
            continue
        legs = []
        for leg in j.legs:
            ride = isinstance(leg, Ride)  # a walk cannot occur (no transfers.txt); if it does, let it show
            legs.append({"trip": leg.trip_id if ride else "walk",
                         "from": tt.stop_ids[leg.board_stop if ride else leg.from_stop],
                         "dep": _minutes(leg.depart),
                         "to": tt.stop_ids[leg.alight_stop if ride else leg.to_stop],
                         "arr": _minutes(leg.arrive)})
        answers.append({"found": True, "arrival": _minutes(j.arrive), "legs": legs})
    return {"answers": answers}


def probe(sc: str, d: Path, bp) -> list:
    d = Path(d)
    canon = bp.canon(sc)
    feed = d / "absent.json" if sc == "missing_file" else _feed(d / "feed", canon, every_day=True)
    if sc == "malformed_timetable":
        (feed / "stop_times.txt").write_text(bp.MALFORMED, encoding="utf-8")
    start, dest, depart = bp.query(sc)
    return ["-m", "busplanner", str(feed), "--from", start, "--to", dest, "--depart", depart,
            "--min-change", str(canon["min_change"])]
