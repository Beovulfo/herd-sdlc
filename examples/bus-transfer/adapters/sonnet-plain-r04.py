"""Scorer adapter for busplan (Go CLI reading a GTFS folder). See ADAPTER_SPEC.md.

busplan prints no trip id, so each trip's id is written as its trip_headsign, which it does print.
One service day is expressed with calendar_dates.txt, so trips do not repeat on later dates.
"""
import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

DAY = date(2026, 12, 1)
GOCACHE = os.path.join(tempfile.gettempdir(), "bus-adapter-gocache-sonnet-plain-r04")


def go_env():
    return dict(os.environ, GOCACHE=GOCACHE, GOTOOLCHAIN="local", GOPROXY="off", GOFLAGS="", GOWORK="off")


def build(project, tmp):
    src = Path(tmp) / "src"
    shutil.copytree(project, src, ignore=shutil.ignore_patterns(".git"))
    exe = str(Path(tmp) / "busplan-built")
    p = subprocess.run(["go", "build", "-o", exe, "."], cwd=src, env=go_env(), capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError("go build failed:\n" + p.stderr)
    return exe


def hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def write_feed(feed, canon):
    feed.mkdir()

    def table(name, head, rows):
        with open(feed / name, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows([head, *rows])

    trips = canon["trips"]
    table("stops.txt", ["stop_id", "stop_name"], canon["stops"])
    table("routes.txt", ["route_id", "route_short_name", "route_type"],
          [[r, r, 3] for r in dict.fromkeys(t["route"] for t in trips)])
    table("trips.txt", ["route_id", "service_id", "trip_id", "trip_headsign"],
          [[t["route"], "d", t["id"], t["id"]] for t in trips])
    table("stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
          [[t["id"], hhmm(a) + ":00", hhmm(d) + ":00", s, i]
           for t in trips for i, (s, a, d) in enumerate(t["times"], 1)])
    table("calendar_dates.txt", ["service_id", "date", "exception_type"], [["d", DAY.strftime("%Y%m%d"), 1]])


CLOCK = r"(\d\d):(\d\d)(?: \((\w{3} \d+ \w{3})\))?"


def minutes(h, m, label, asked_day):
    """A printed time; the "(Wed 2 Dec)" label is present only when it is not on the asked date."""
    day = datetime.strptime(f"{label} {DAY.year}", "%a %d %b %Y").date() if label else asked_day
    return (day - DAY).days * 1440 + int(h) * 60 + int(m)


def parse(block, asked_day):
    head = re.match(rf"Leave {CLOCK}, arrive {CLOCK} \(", block[0])
    if not head:
        return {"found": False}  # "No journey possible: ..." or "error: ..."
    legs, trip = [], None
    for line in block[1:]:
        if m := re.fullmatch(r"  Bus .* towards (.*)", line):
            trip = m[1]
        elif m := re.fullmatch(rf"    board  {CLOCK} at .*\[(.*)\]", line):
            leg = {"trip": trip, "from": m[4], "dep": minutes(m[1], m[2], m[3], asked_day)}
        elif m := re.fullmatch(rf"    get off {CLOCK} at .*\[(.*)\]", line):
            legs.append({**leg, "to": m[4], "arr": minutes(m[1], m[2], m[3], asked_day)})
        elif not line.startswith("  Change at "):
            raise RuntimeError(f"unexpected output line: {line!r}")
    return {"found": True, "arrival": minutes(*head.group(4, 5, 6), asked_day), "legs": legs}


def worker(project: Path, canon: dict) -> dict:
    queries = canon["queries"]
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(project, tmp)
        feed = Path(tmp) / "feed"
        write_feed(feed, canon)
        days = [DAY + timedelta(q["depart"] // 1440) for q in queries]
        stdin = "".join(f"{q['from']} ; {q['to']} ; {hhmm(q['depart'] % 1440)} ; {d.isoformat()}\n"
                        for q, d in zip(queries, days))
        p = subprocess.run([exe, "-feed", str(feed), "-interactive", "-min-change", str(canon["min_change"])],
                           input=stdin, capture_output=True, text=True, cwd=tmp)
    if p.returncode == 1 and not p.stdout and p.stderr.startswith("error:"):
        return {"answers": [{"found": False} for _ in queries]}  # the feed was rejected
    if p.returncode:
        raise RuntimeError(f"busplan exit {p.returncode}:\n{p.stderr[-4000:]}")
    blocks = []
    for line in p.stdout.splitlines():
        if line.startswith(("Leave ", "No journey possible", "error:")):
            blocks.append([line])
        elif blocks and blocks[-1][0].startswith("Leave "):
            blocks[-1].append(line)  # other continuation lines belong to a multi-line error
    if len(blocks) != len(queries):
        raise RuntimeError(f"{len(blocks)} answers for {len(queries)} queries:\n{p.stdout[-4000:]}")
    return {"answers": [parse(b, d) for b, d in zip(blocks, days)]}


SHIM = """import os, re, subprocess, sys, tempfile
sys.dont_write_bytecode = True
sys.path.insert(0, {here!r})
import importlib.util
spec = importlib.util.spec_from_file_location("adapter", {adapter!r})
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as tmp:
    exe = a.build(os.getcwd(), tmp)
    p = subprocess.run([exe, *sys.argv[1:]], capture_output=True)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
if p.returncode < 0 or re.search(rb"^(panic:|fatal error:)", p.stderr, re.M):
    print("Traceback (panic)", file=sys.stderr)
sys.exit(p.returncode if p.returncode >= 0 else 128 - p.returncode)
"""


def probe(sc: str, d: Path, bp) -> list:
    # Warm the cache for the standard library, so the build stays inside the probe's per-scenario timeout.
    subprocess.run(["go", "build", "archive/zip", "bufio", "encoding/binary", "encoding/csv", "flag", "fmt",
                    "io/fs", "math", "slices", "time", "time/tzdata"], cwd=d, env=go_env(), check=True)
    d = Path(d).resolve()
    shim = d / "shim.py"
    adapter = str(Path(__file__).resolve())
    shim.write_text(SHIM.format(here=str(d), adapter=adapter))
    feed = d / "feed"
    if sc == "missing_file":
        feed = d / "absent.json"
    else:
        write_feed(feed, bp.canon(sc))
        if sc == "malformed_timetable":
            (feed / "stop_times.txt").write_text(bp.MALFORMED)
    start, dest, depart = bp.query(sc)
    return [str(shim), "-feed", str(feed), "-from", start, "-to", dest, "-time", depart,
            "-date", DAY.isoformat(), "-min-change", str(bp.canon(sc)["min_change"])]
