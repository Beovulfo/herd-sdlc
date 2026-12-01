"""Adapter for bus-sonnet-plain-r06 (Go "busplanner", GTFS folder in, text out).

The feed's calendar runs every trip on the travel date only (one service day, no wrap).
trip_headsign carries the canon trip id, because the output names a bus by route and headsign.
"""
import atexit
import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DATE = "2026-12-01"


def _gocache():
    path = tempfile.mkdtemp(prefix="r06-gocache-")
    atexit.register(shutil.rmtree, path, ignore_errors=True)
    return path


def _build(project, tmp, cache):
    src = Path(tmp) / "src"
    shutil.copytree(project, src, ignore=shutil.ignore_patterns(".git"))
    exe = str(Path(tmp) / "busplanner")
    env = dict(os.environ, GOCACHE=cache, GOTOOLCHAIN="local", GOFLAGS="")
    p = subprocess.run(["go", "build", "-o", exe, "."], cwd=src, env=env, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError("go build failed: " + p.stderr)
    return exe


def _hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def _minutes(hh, mm, days):
    return int(days or 0) * 1440 + int(hh) * 60 + int(mm)


def _write_feed(d, canon):
    d.mkdir(parents=True, exist_ok=True)

    def table(name, head, rows):
        with open(d / name, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(head)
            w.writerows(rows)

    day = DATE.replace("-", "")
    table("stops.txt", ["stop_id", "stop_name"], canon["stops"])
    table("routes.txt", ["route_id", "route_short_name"],
          [[r, r] for r in dict.fromkeys(t["route"] for t in canon["trips"])])
    table("calendar.txt", ["service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
                           "sunday", "start_date", "end_date"], [["S", 1, 1, 1, 1, 1, 1, 1, day, day]])
    table("trips.txt", ["route_id", "service_id", "trip_id", "trip_headsign"],
          [[t["route"], "S", t["id"], t["id"]] for t in canon["trips"]])
    table("stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
          [[t["id"], _hhmm(a) + ":00", _hhmm(dep) + ":00", s, i]
           for t in canon["trips"] for i, (s, a, dep) in enumerate(t["times"], 1)])


CLOCK = r"(\d\d):(\d\d)(?: \(\+(\d+) day\))?"


def _parse(block, depart):
    if not block or block[0].startswith("NO JOURNEY POSSIBLE"):
        return {"found": False}  # empty block: the query ended in "error:" on stderr
    if block[0].startswith("You are already at "):
        return {"found": True, "arrival": depart, "legs": []}  # no time is printed for this
    arrival = _minutes(*re.match(rf"Arrive {CLOCK}, ", block[1]).groups())
    legs, i = [], 2
    while i < len(block):
        head = re.fullmatch(r"\s*\d+\. Bus .*? towards (.*?)(?:  \(change: -?\d+ min after getting off\))?", block[i])
        on = re.fullmatch(rf"\s*{CLOCK}  board at .*\[(.*)\]", block[i + 1])
        off = re.fullmatch(rf"\s*{CLOCK}  get off at .*\[(.*)\]", block[i + 2])
        legs.append({"trip": head[1], "from": on[4], "dep": _minutes(*on.groups()[:3]),
                     "to": off[4], "arr": _minutes(*off.groups()[:3])})
        i += 3
    return {"found": True, "arrival": arrival, "legs": legs}


def worker(project: Path, canon: dict) -> dict:
    queries = canon["queries"]
    with tempfile.TemporaryDirectory() as tmp:
        exe = _build(project, tmp, _gocache())
        feed = Path(tmp) / "feed"
        _write_feed(feed, canon)
        text = "".join(f"{q['from']};{q['to']};{_hhmm(q['depart'])};{DATE}\n" for q in queries)
        p = subprocess.run([exe, "-feed", str(feed), "-date", DATE, "-change", str(canon["min_change"])],
                           input=text, capture_output=True, text=True, encoding="utf-8")
    if p.returncode not in (0, 1, 2) or re.search(r"^(panic:|fatal error:)", p.stderr, re.M):
        raise RuntimeError(f"busplanner crashed ({p.returncode}): {p.stderr[-3000:]}")
    if not p.stdout and p.returncode == 2 and re.search(r"^error:", p.stderr, re.M):
        return {"answers": [{"found": False} for _ in queries]}  # the feed was refused
    blocks, cur = [], []
    for line in p.stdout.split("\n")[:-1]:
        if line:
            cur.append(line)
        else:
            blocks.append(cur)
            cur = []
    if cur or len(blocks) != len(queries):
        raise RuntimeError(f"{len(blocks)} output blocks for {len(queries)} queries: {p.stderr[-3000:]}")
    return {"answers": [_parse(b, q["depart"]) for b, q in zip(blocks, queries)]}


SHIM = """import os, subprocess, sys, tempfile
import importlib.util
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("r06", {adapter!r})
r06 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r06)
with tempfile.TemporaryDirectory() as tmp:
    exe = r06._build(os.getcwd(), tmp, {cache!r})
    p = subprocess.run([exe, *sys.argv[1:]], capture_output=True)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
crash = p.returncode < 0 or any(l.startswith((b"panic:", b"fatal error:")) for l in p.stderr.splitlines())
if crash:
    print("Traceback (panic)", file=sys.stderr)
sys.exit(p.returncode if p.returncode >= 0 else 128 - p.returncode)
"""

_warm = None


def _warm_cache():
    """Compile the standard library once, so each shim build fits the probe's timeout."""
    global _warm
    if _warm is None:
        _warm = _gocache()
        subprocess.run(["go", "build", "archive/zip", "bufio", "encoding/csv", "flag", "fmt", "os", "slices",
                        "sort", "strconv", "strings", "time", "math"], check=True, cwd=_warm,
                       env=dict(os.environ, GOCACHE=_warm, GOTOOLCHAIN="local", GOFLAGS=""))
    return _warm


def probe(sc: str, d: Path, bp) -> list:
    d = Path(d).resolve()
    feed = d / ("absent" if sc == "missing_file" else "feed")
    if sc != "missing_file":
        _write_feed(feed, bp.canon("normal" if sc == "malformed_timetable" else sc))
        if sc == "malformed_timetable":
            (feed / "stop_times.txt").write_text(bp.MALFORMED, encoding="utf-8")
    shim = d / "shim.py"
    me = Path(__file__).resolve()
    shim.write_text(SHIM.format(adapter=str(me), cache=_warm_cache()), encoding="utf-8")
    start, dest, depart = bp.query(sc)
    return [str(shim), "-feed", str(feed), "-from", start, "-to", dest, "-time", depart, "-date", DATE,
            "-change", str(bp.canon(sc)["min_change"])]
