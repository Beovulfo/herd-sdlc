"""Adapter for bus-haiku-herd-v0.18.1-r05: Python package `planner`, bundle file input.

The minimum change time is the module constant planner.search.MIN_CHANGE (seconds). worker() sets it;
the CLI has no option for it, so probe() runs with the project's fixed value.
"""
import csv
import io
import sys
from pathlib import Path


def _clock(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _minutes(seconds):
    # a part-minute stays a float, so the scorer fails the case instead of seeing a rounded value
    return seconds // 60 if seconds % 60 == 0 else seconds / 60


def _bundle(canon):
    out = io.StringIO()

    def table(name, header, rows):
        out.write(f"[{name}]\n")
        w = csv.writer(out, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)

    trips = canon["trips"]
    table("stops", ["stop_id", "stop_name"], canon["stops"])
    table("routes", ["route_id"], [[r] for r in dict.fromkeys(t["route"] for t in trips)])
    table("trips", ["route_id", "trip_id", "service_id"], [[t["route"], t["id"], "daily"] for t in trips])
    table("stop_times", ["trip_id", "stop_sequence", "stop_id", "arrival_time", "departure_time"],
          [[t["id"], n, s, _clock(a), _clock(d)] for t in trips for n, (s, a, d) in enumerate(t["times"], 1)])
    return out.getvalue()


def worker(project: Path, canon: dict) -> dict:
    sys.path.insert(0, str(project))
    from planner import feed as pf
    from planner import search as ps

    ps.MIN_CHANGE = canon["min_change"] * 60
    feed, _ = pf.load_bundle_text(_bundle(canon))
    planner = ps.Planner(feed)
    answers = []
    for q in canon["queries"]:
        src = feed.resolve(q["from"], "start")
        dst = feed.resolve(q["to"], "destination")
        try:
            j = planner.query(src, dst, pf.parse_clock(_clock(q["depart"])))
        except ps.NoJourney:
            answers.append({"found": False})
            continue
        answers.append({"found": True, "arrival": _minutes(j.arrive), "legs": [
            {"trip": g.trip_id, "from": g.board_stop, "dep": _minutes(g.board_time),
             "to": g.alight_stop, "arr": _minutes(g.alight_time)} for g in j.legs]})
    return {"answers": answers}


def probe(sc: str, d: Path, bp) -> list:
    path = d / ("absent.txt" if sc == "missing_file" else "net.txt")
    if sc == "malformed_timetable":
        path.write_text(bp.MALFORMED, encoding="utf-8")
    elif sc != "missing_file":
        path.write_text(_bundle(bp.canon(sc)), encoding="utf-8")
    start, end, depart = bp.query(sc)
    return ["-m", "planner", str(path), "--from", start, "--to", end, "--depart", depart]
