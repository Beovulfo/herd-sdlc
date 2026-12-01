"""Adapter for bus-sonnet-plain-r01: a Go command-line planner (package main) reading a GTFS directory."""
import csv
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

DATE = "2026-12-01"
GOCACHE = os.path.join(tempfile.gettempdir(), "adapter-gocache-bus-sonnet-plain-r01")
CLOCK = r"~?(\d+):(\d\d)(?::(\d\d))?(?: \(\+(\d+) day\))?"


def hhmm(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def minutes(h, m, s, d):
    if s and int(s):
        raise ValueError("project printed a time that is not a whole minute")
    return int(d or 0) * 1440 + int(h) * 60 + int(m)


def write_feed(d, canon):
    d.mkdir(parents=True, exist_ok=True)

    def table(name, header, rows):
        with open(d / name, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)

    trips = canon["trips"]
    table("stops.txt", ["stop_id", "stop_name"], canon["stops"])
    table("routes.txt", ["route_id", "route_short_name"], [[r, r] for r in dict.fromkeys(t["route"] for t in trips)])
    table("trips.txt", ["route_id", "service_id", "trip_id"], [[t["route"], "S", t["id"]] for t in trips])
    table("stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
          [[t["id"], hhmm(a) + ":00", hhmm(b) + ":00", s, i]
           for t in trips for i, (s, a, b) in enumerate(t["times"], 1)])
    # One service day only: the service runs on the query date and no other.
    table("calendar_dates.txt", ["service_id", "date", "exception_type"], [["S", DATE.replace("-", ""), 1]])


def build(project, tmp):
    """Build a copy of the project in tmp, return the binary."""
    src, exe = Path(tmp) / "src", Path(tmp) / "planner.bin"
    shutil.copytree(project, src, ignore=shutil.ignore_patterns(".git"))
    p = subprocess.run(["go", "build", "-o", str(exe), "."], cwd=src, capture_output=True, text=True,
                       env={**os.environ, "GOCACHE": GOCACHE, "GOTOOLCHAIN": "local"})
    if p.returncode:
        raise RuntimeError("go build failed:\n" + p.stderr)
    return str(exe)


def find_trip(canon, route, a, dep, b, arr):
    """Canon id of the trip of this route that makes the printed ride; the project prints only the route."""
    for t in canon["trips"]:
        if t["route"] == route:
            for i, (s, _, d) in enumerate(t["times"]):
                if (s, d) == (a, dep) and any((x, y) == (b, arr) for x, y, _ in t["times"][i + 1:]):
                    return t["id"]
    return route  # no such ride in the network: let the scorer see it


def parse(block, canon):
    if block.startswith("error:") or "\nNO JOURNEY POSSIBLE:" in block:
        return {"found": False}
    labels = {(f"{n} [{i}]" if n else i): i for i, n in canon["stops"]}
    if "\nYou are already at your destination." in block:
        m = re.search("leaving at or after " + CLOCK, block.splitlines()[0])
        return {"found": True, "arrival": minutes(*m.groups()), "legs": []}
    legs, arrival = [], None
    for line in block.splitlines()[1:]:
        if m := re.fullmatch(rf"  {CLOCK}  board bus (.*?) at (.*)", line):
            route, dep, a = m[5], minutes(*m.groups()[:4]), labels.get(m[6], m[6])
        elif m := re.fullmatch(rf"  {CLOCK}  get off at (.*)", line):
            arr, b = minutes(*m.groups()[:4]), labels.get(m[5], m[5])
            legs.append({"trip": find_trip(canon, route, a, dep, b, arr), "from": a, "dep": dep, "to": b, "arr": arr})
        elif m := re.match(f"Arrive {CLOCK} after ", line):
            arrival = minutes(*m.groups())
    if arrival is None or not legs:
        raise RuntimeError("unreadable planner output:\n" + block)
    return {"found": True, "arrival": arrival, "legs": legs}


def worker(project, canon):
    queries = canon["queries"]
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(project, tmp)
        feed = Path(tmp) / "feed"
        write_feed(feed, canon)
        p = subprocess.run([exe, "-data", str(feed), "-date", DATE, "-change", str(canon["min_change"])],
                           input="".join(f"{q['from']};{q['to']};{hhmm(q['depart'])}\n" for q in queries),
                           capture_output=True, text=True, timeout=600)
    if p.returncode == 2 and p.stderr.startswith(("error:", "warning:")) and "\nerror:" in "\n" + p.stderr \
            and "panic" not in p.stderr:
        return {"answers": [{"found": False} for _ in queries]}  # the project refused the input
    if p.returncode:
        raise RuntimeError(f"planner exit {p.returncode}:\n{p.stderr}")
    blocks = [b for b in p.stdout.split("\n\n") if b.strip()]
    if len(blocks) != len(queries):
        raise RuntimeError(f"{len(blocks)} answers for {len(queries)} queries:\n{p.stdout[-2000:]}")
    return {"answers": [parse(b, canon) for b in blocks]}


SHIM = '''import importlib.util, os, signal, subprocess, sys, tempfile
spec = importlib.util.spec_from_file_location("adapter", ADAPTER)
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as tmp:
    p = subprocess.run([a.build(os.getcwd(), tmp), *sys.argv[1:]], capture_output=True)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
if b"goroutine " in p.stderr and (b"panic:" in p.stderr or b"fatal error:" in p.stderr):
    print("Traceback (panic)", file=sys.stderr)
sys.stdout.flush()
sys.stderr.flush()
if p.returncode < 0:
    os.kill(os.getpid(), -p.returncode)
sys.exit(p.returncode)
'''


def probe(sc, d, bp):
    d = Path(d).resolve()
    # Warm the adapter's build cache here, outside the scenario's timeout.
    subprocess.run(["go", "build", "archive/zip", "bufio", "cmp", "encoding/csv", "flag", "fmt", "slices", "sort",
                    "strconv", "time"], cwd=d, check=True, capture_output=True,
                   env={**os.environ, "GOCACHE": GOCACHE, "GOTOOLCHAIN": "local"})
    canon = bp.canon(sc)
    feed = d / ("absent.json" if sc == "missing_file" else "feed")
    if sc != "missing_file":
        write_feed(feed, canon)
    if sc == "malformed_timetable":
        for f in feed.iterdir():
            f.write_text(bp.MALFORMED)
    shim = d / "shim.py"
    shim.write_text(f"ADAPTER = {str(Path(__file__).resolve())!r}\n" + SHIM)
    start, dest, depart = bp.query(sc)
    return [str(shim), "-data", str(feed), "-from", start, "-to", dest, "-time", depart,
            "-date", DATE, "-change", str(canon["min_change"])]
