"""Adapter for a Go/GTFS bus planner (ADAPTER_SPEC.md). Builds from a temp copy; the project is only read."""
import csv
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

DAY = date(2026, 12, 1)  # the single service day


def _build(project, tmp):
    src, exe = Path(tmp) / "src", Path(tmp) / "planner"
    shutil.copytree(project, src, ignore=shutil.ignore_patterns(".git", "bin"))
    p = subprocess.run(["go", "build", "-o", str(exe), "./cmd/planner"], cwd=src, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError("go build failed: " + p.stderr)
    return str(exe)


def _clock(m):
    return f"{m // 60:02d}:{m % 60:02d}:00"


def _table(d, name, head, rows):
    with open(d / name, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(head)
        w.writerows(rows)


def _feed(d, canon):
    d.mkdir(parents=True, exist_ok=True)
    _table(d, "agency.txt", ["agency_name", "agency_url", "agency_timezone"], [["Bus", "http://example.com", "UTC"]])
    _table(d, "stops.txt", ["stop_id", "stop_name"], canon["stops"])
    _table(d, "routes.txt", ["route_id", "route_short_name", "route_type"],
           [[r, r, 3] for r in dict.fromkeys(t["route"] for t in canon["trips"])])
    _table(d, "calendar_dates.txt", ["service_id", "date", "exception_type"], [["S", DAY.strftime("%Y%m%d"), 1]])
    _table(d, "trips.txt", ["route_id", "service_id", "trip_id"], [[t["route"], "S", t["id"]] for t in canon["trips"]])
    _table(d, "stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
           [[t["id"], _clock(a), _clock(dp), s, i] for t in canon["trips"] for i, (s, a, dp) in enumerate(t["times"], 1)])


def _minutes(iso):
    t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    if t.second:
        raise ValueError("not a whole minute: " + iso)
    return (t.date() - DAY).days * 1440 + t.hour * 60 + t.minute


def _answer(exe, feed, canon, q):
    day, m = divmod(q["depart"], 1440)
    depart = f"{DAY + timedelta(days=day)} {m // 60:02d}:{m % 60:02d}"
    # window 72h: covers any time of the one service day (only that date has service)
    p = subprocess.run([exe, "-feed", str(feed), "-from", q["from"], "-to", q["to"], "-depart", depart,
                        "-min-change", f"{canon['min_change']}m", "-window", "72h", "-json"],
                       capture_output=True, text=True, timeout=60)
    # exit 2 "no journey" = not possible; exit 1 = the project reports an error instead of a journey
    if p.returncode == 1 or (p.returncode == 2 and p.stdout.startswith("no journey")):
        return {"found": False}
    if p.returncode:  # crash: let it show
        raise RuntimeError(f"planner crashed ({p.returncode}): {p.stderr[-1000:]}")
    out = json.loads(p.stdout)
    return {"found": True, "arrival": _minutes(out["arrive"]),
            "legs": [{"trip": g["trip"], "from": g["from_id"], "dep": _minutes(g["board"]),
                      "to": g["to_id"], "arr": _minutes(g["alight"])} for g in out["legs"] or []]}


def worker(project: Path, canon: dict) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        exe = _build(project, tmp)
        feed = Path(tmp) / "feed"
        _feed(feed, canon)
        return {"answers": [_answer(exe, feed, canon, q) for q in canon["queries"]]}


SHIM = '''import os, subprocess, sys, tempfile
import importlib.util
spec = importlib.util.spec_from_file_location("adapter", {adapter!r})
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as tmp:
    exe = a._build(os.environ.get("BUS_PROJECT") or os.getcwd(), tmp)
    p = subprocess.run([exe, *sys.argv[1:]], capture_output=True)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
if p.returncode < 0 or (p.returncode == 2 and (b"panic:" in p.stderr or b"fatal error:" in p.stderr)):
    print("Traceback (panic)", file=sys.stderr)
sys.exit(p.returncode if p.returncode >= 0 else 128 - p.returncode)
'''


def probe(sc: str, d: Path, bp) -> list:
    d = Path(d).resolve()
    feed = d / "feed"
    if sc == "missing_file":
        feed = d / "absent"
    else:
        _feed(feed, bp.canon(sc))
        if sc == "malformed_timetable":
            (feed / "stop_times.txt").write_text(bp.MALFORMED)
    shim = d / "shim.py"
    me = Path(__file__).resolve()
    shim.write_text(SHIM.format(adapter=str(me)))
    start, dest, depart = bp.query(sc)
    return [str(shim), "-feed", str(feed), "-from", start, "-to", dest, "-depart", depart,
            "-date", DAY.isoformat(), "-min-change", f"{bp.MIN_CHANGE}m"]
