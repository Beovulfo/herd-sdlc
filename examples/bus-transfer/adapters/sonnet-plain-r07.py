"""Adapter for bus-sonnet-plain-r07: a Go CLI reading a GTFS folder. See ADAPTER_SPEC.md.

The project has no Python module, so worker() builds a temp copy and uses its batch mode (queries on stdin).
All trips run on one service date (DAY); a departure past 24:00 is asked as a time on the following date.
"""
import atexit
import csv
import datetime as dt
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DAY = dt.date(2026, 12, 1)
CACHE = tempfile.mkdtemp(prefix="r07-gocache-")
atexit.register(shutil.rmtree, CACHE, True)
GOENV = {"GOCACHE": CACHE, "GOTOOLCHAIN": "local", "GOFLAGS": "", "GOWORK": "off"}
STD = ("archive/zip bufio encoding/csv errors flag fmt io io/fs math os path slices sort strconv strings "
       "time time/tzdata").split()

CLOCK = r"(\d\d:\d\d(?: \(\w{3} \d{1,2} \w{3}\))?)"
ARRIVE = re.compile(rf"Arrive {CLOCK}\. Leaving from ")
BUS = re.compile(rf"  Bus .*?  {CLOCK} .* \[([^\]]*)\] -> {CLOCK} .* \[([^\]]*)\]  \(\d+ stop\(s\), trip (.*)\)")

# Runs with the project folder as cwd; builds a copy of it inside its own scenario folder.
SHIM = '''import os, shutil, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
src, exe = os.path.join(here, "src"), os.path.join(here, "journey.bin")
shutil.copytree(os.getcwd(), src, ignore=shutil.ignore_patterns(".git", "journey"), dirs_exist_ok=True)
subprocess.run(["go", "build", "-o", exe, "."], cwd=src, env=dict(os.environ, **GOENV), check=True)
p = subprocess.run([exe, *sys.argv[1:]], capture_output=True)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
if p.returncode and (b"panic:" in p.stderr or b"fatal error:" in p.stderr):
    print("Traceback (panic)")
sys.stdout.flush()
sys.stderr.flush()
if p.returncode < 0:
    os.kill(os.getpid(), -p.returncode)
sys.exit(p.returncode)
'''


def hhmm(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def table(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def write_feed(d, canon):
    d.mkdir(parents=True, exist_ok=True)
    trips = canon["trips"]
    table(d / "stops.txt", ["stop_id", "stop_name"], canon["stops"])
    table(d / "routes.txt", ["route_id", "route_short_name"], [[r, r] for r in dict.fromkeys(t["route"] for t in trips)])
    table(d / "trips.txt", ["trip_id", "route_id", "service_id"], [[t["id"], t["route"], "S"] for t in trips])
    table(d / "calendar_dates.txt", ["service_id", "date", "exception_type"], [["S", DAY.strftime("%Y%m%d"), 1]])
    table(d / "stop_times.txt", ["trip_id", "stop_id", "stop_sequence", "arrival_time", "departure_time"],
          [[t["id"], s, i, hhmm(a) + ":00", hhmm(b) + ":00"] for t in trips for i, (s, a, b) in enumerate(t["times"])])


def minutes(text, query_date):
    """'HH:MM' or 'HH:MM (Wed 2 Dec)' to minutes since DAY 00:00; no suffix means the query's date."""
    clock, _, suffix = text.partition(" (")
    date = query_date
    if suffix:
        day, month = suffix.rstrip(")").split()[1:]
        date = dt.datetime.strptime(f"{day} {month} {DAY.year}", "%d %b %Y").date()
        if date < DAY:
            date = date.replace(year=DAY.year + 1)
    h, m = clock.split(":")
    return (date - DAY).days * 1440 + int(h) * 60 + int(m)


def answer(block, query, query_date):
    lines = block.split("\n")
    if lines[0].startswith(("NO JOURNEY POSSIBLE", "error:")):
        return {"found": False}
    if lines == ["You are already at your destination."]:
        return {"found": True, "arrival": query["depart"], "legs": []}
    head = ARRIVE.match(lines[0])
    if not head:
        raise RuntimeError(f"unreadable answer: {block!r}")
    legs = []
    for line in lines[1:]:
        if line.startswith("  Change at "):
            continue
        m = BUS.fullmatch(line)
        if not m:  # includes Walk lines: the canon network has no walking
            raise RuntimeError(f"unreadable leg: {line!r}")
        legs.append({"trip": m[5], "from": m[2], "dep": minutes(m[1], query_date),
                     "to": m[4], "arr": minutes(m[3], query_date)})
    return {"found": True, "arrival": minutes(head[1], query_date), "legs": legs}


def worker(project: Path, canon: dict) -> dict:
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        shutil.copytree(project, t / "src", ignore=shutil.ignore_patterns(".git", "journey"))
        subprocess.run(["go", "build", "-o", str(t / "journey.bin"), "."], cwd=t / "src",
                       env=dict(os.environ, **GOENV), check=True)
        write_feed(t / "feed", canon)
        queries = canon["queries"]
        if not queries:
            return {"answers": []}
        dates = [DAY + dt.timedelta(days=q["depart"] // 1440) for q in queries]
        stdin = "".join(f"{q['from']};{q['to']};{d.isoformat()};{hhmm(q['depart'] % 1440)}\n"
                        for q, d in zip(queries, dates))
        p = subprocess.run([str(t / "journey.bin"), "-data", str(t / "feed"), "-min-change", str(canon["min_change"])],
                           input=stdin, capture_output=True, text=True, encoding="utf-8")
        crashed = "panic:" in p.stderr or "fatal error:" in p.stderr
        if p.returncode == 2 and not crashed and "cannot load timetable:" in p.stderr:
            return {"answers": [{"found": False} for _ in queries]}
        if p.returncode or crashed:
            raise RuntimeError(f"journey exited {p.returncode}: {p.stderr[-3000:]}")
        blocks = [b for b in p.stdout.split("\n\n") if b]
        if len(blocks) != len(queries):
            raise RuntimeError(f"{len(blocks)} answers for {len(queries)} queries: {p.stdout[-2000:]!r}")
        return {"answers": [answer(b, q, d) for b, q, d in zip(blocks, queries, dates)]}


def probe(sc: str, d: Path, bp) -> list:
    d = Path(d).resolve()
    # Warm the standard library so the shim's build fits in the probe's timeout.
    subprocess.run(["go", "build", *STD], cwd=d, env=dict(os.environ, **GOENV), check=True)
    shim = d / "shim.py"
    shim.write_text(SHIM.replace("**GOENV", f"**{GOENV!r}"), encoding="utf-8")
    feed = d / "feed"
    canon = bp.canon(sc)
    if sc == "missing_file":
        feed = d / "absent.json"
    else:
        write_feed(feed, canon)
        if sc == "malformed_timetable":
            (feed / "stop_times.txt").write_text(bp.MALFORMED, encoding="utf-8")
    start, dest, depart = bp.query(sc)
    return [str(shim), "-data", str(feed), "-min-change", str(canon["min_change"]),
            "-from", start, "-to", dest, "-date", DAY.isoformat(), "-time", depart]
