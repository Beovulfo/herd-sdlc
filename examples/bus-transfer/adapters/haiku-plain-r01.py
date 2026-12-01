"""Adapter for a Go planner (busplan): GTFS folder in, text on stdout out."""
import atexit
import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DATE = "2026-11-30"
DAY = "20261130"
TIME = r"(\d+):(\d\d):(\d\d)(?: \(\+(\d+) day\))?"
RIDE = re.compile(rf"^  Bus (.+?)  board (.+?) at {TIME}, alight (.+?) at {TIME}$")
_built = {}


def build(project):
    """go build a copy of the project in a temp dir; return the binary."""
    key = str(project)
    if key not in _built:
        tmp = Path(tempfile.mkdtemp(prefix="busplan-adapter-"))
        atexit.register(shutil.rmtree, tmp, True)
        shutil.copytree(project, tmp / "src", ignore=shutil.ignore_patterns(".git"))
        env = dict(os.environ, GOFLAGS="-buildvcs=false",
                   GOCACHE=os.path.join(tempfile.gettempdir(), "bus-adapter-gocache"))
        p = subprocess.run(["go", "build", "-o", str(tmp / "busplan"), "./cmd/busplan"],
                           cwd=tmp / "src", env=env, capture_output=True, text=True)
        if p.returncode:
            raise RuntimeError("go build failed:\n" + p.stderr)
        _built[key] = str(tmp / "busplan")
    return _built[key]


def clock(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}:00"


def table(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def write_feed(d, canon, names):
    """GTFS folder. No routes.txt, so the output names each bus by its trip id."""
    d.mkdir(parents=True, exist_ok=True)
    table(d / "stops.txt", ["stop_id", "stop_name", "stop_lat", "stop_lon"],
          [[s, n if names else s, i * 0.01, 0] for i, (s, n) in enumerate(canon["stops"])])
    table(d / "trips.txt", ["route_id", "service_id", "trip_id"],
          [[t["route"], "S", t["id"]] for t in canon["trips"]])
    table(d / "stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
          [[t["id"], clock(a), clock(dep), s, i] for t in canon["trips"] for i, (s, a, dep) in enumerate(t["times"])])
    # one service day only, so the previous day's trips are never added
    table(d / "calendar.txt", ["service_id", "monday", "tuesday", "wednesday", "thursday", "friday",
                               "saturday", "sunday", "start_date", "end_date"],
          [["S", 1, 1, 1, 1, 1, 1, 1, DAY, DAY]])


def argv(feed, start, dest, depart, min_change):
    return ["-gtfs", str(feed), "-from", start, "-to", dest, "-date", DATE, "-time", depart,
            "-min-change", f"{min_change}m", "-max-walk", "0"]


def minutes(h, m, s, day):
    if int(s):
        raise ValueError(f"time with seconds in output: {h}:{m}:{s}")
    return int(day or 0) * 1440 + int(h) * 60 + int(m)


def parse(code, out, err, depart):
    if code == 1 and out.startswith("No journey"):
        return {"found": False}
    if code == 0 and out.startswith("Origin and destination are the same stop"):
        return {"found": True, "arrival": depart, "legs": []}
    head = re.match(rf"Earliest arrival {TIME} ", out)
    if code or not head:
        raise RuntimeError(f"busplan exit {code}\nstdout: {out}\nstderr: {err}")
    legs = []
    for line in out.splitlines():
        m = RIDE.match(line)
        if m:
            g = m.groups()
            legs.append({"trip": g[0], "from": g[1], "dep": minutes(*g[2:6]), "to": g[6], "arr": minutes(*g[7:11])})
        elif line.startswith(("  Bus ", "  Walk ")):
            raise RuntimeError("unexpected leg line: " + line)
    return {"found": True, "arrival": minutes(*head.groups()), "legs": legs}


def worker(project, canon):
    binary = build(project)
    answers = []
    with tempfile.TemporaryDirectory() as t:
        feed = Path(t) / "feed"
        write_feed(feed, canon, names=False)  # stop_name = id, as output prints names only
        for q in canon["queries"]:
            h, m = divmod(q["depart"], 60)
            p = subprocess.run([binary, *argv(feed, q["from"], q["to"], f"{h:02d}:{m:02d}", canon["min_change"])],
                               capture_output=True, text=True, timeout=60)
            answers.append(parse(p.returncode, p.stdout, p.stderr, q["depart"]))
    return {"answers": answers}


SHIM = """import subprocess, sys
p = subprocess.run([{binary!r}, *sys.argv[1:]], capture_output=True)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
if b"panic:" in p.stderr and b"goroutine" in p.stderr:
    sys.stderr.buffer.write(b"Traceback (go panic)\\n")
sys.stderr.flush()
sys.stdout.flush()
if p.returncode < 0:
    import os
    os.kill(os.getpid(), -p.returncode)
sys.exit(p.returncode)
"""


def probe(sc, d, bp):
    d = Path(d).resolve()
    # probe() gets no project path: BUS_PROJECT, else runs/<adapter name>/run-1/work beside adapters/
    here = Path(__file__).resolve()
    project = Path(os.environ.get("BUS_PROJECT") or here.parents[1] / "runs" / here.stem / "run-1" / "work")
    shim = d / "shim.py"
    shim.write_text(SHIM.format(binary=build(project)))
    canon = bp.canon(sc)
    feed = d / "feed"
    if sc == "missing_file":
        feed = d / "absent.json"
    else:
        write_feed(feed, canon, names=True)
        if sc == "malformed_timetable":
            (feed / "stop_times.txt").write_text(bp.MALFORMED)
    start, dest, depart = bp.query(sc)
    return [str(shim), *argv(feed, start, dest, depart, bp.MIN_CHANGE)]
