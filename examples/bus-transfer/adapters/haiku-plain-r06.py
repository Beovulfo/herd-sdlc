"""Adapter for a Go project: a GTFS feed in, `journey -json` out (see ADAPTER_SPEC.md)."""
import atexit
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DATE = "2026-12-01"
# One build cache per process, so only the first build is cold.
GOCACHE = tempfile.mkdtemp(prefix="gocache-")
atexit.register(shutil.rmtree, GOCACHE, ignore_errors=True)


def build(project, out):
    """Build the CLI from a temp copy of the project; return the binary path."""
    src = Path(out) / "src"
    shutil.copytree(project, src, ignore=shutil.ignore_patterns(".git"))
    exe = Path(out).resolve() / "journey-bin"
    subprocess.run(["go", "build", "-o", str(exe), "./cmd/journey"], cwd=src, check=True,
                   env={**os.environ, "GOCACHE": GOCACHE, "GOPATH": str(exe.parent / "gopath")})
    return str(exe)


def hms(m):
    return f"{m // 60:02d}:{m % 60:02d}:00"


def minutes(text):
    """'HH:MM' or 'HH:MM (+N)' to minutes since the query date's midnight."""
    h, m, n = re.fullmatch(r"(\d+):(\d\d)(?: \(\+(\d+)\))?", text).groups()
    return int(n or 0) * 1440 + int(h) * 60 + int(m)


def write_feed(d, canon):
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    day = DATE.replace("-", "")

    def table(name, header, rows):
        with open(d / name, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)

    trips = canon["trips"]
    table("stops.txt", ["stop_id", "stop_name"], canon["stops"])
    table("routes.txt", ["route_id", "route_short_name"], [[r, r] for r in dict.fromkeys(t["route"] for t in trips)])
    table("calendar_dates.txt", ["service_id", "date", "exception_type"], [["S", day, 1]])
    table("trips.txt", ["route_id", "service_id", "trip_id"], [[t["route"], "S", t["id"]] for t in trips])
    table("stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
          [[t["id"], hms(a), hms(dep), s, i + 1] for t in trips for i, (s, a, dep) in enumerate(t["times"])])


def worker(project: Path, canon: dict) -> dict:
    with tempfile.TemporaryDirectory() as t:
        exe = build(project, t)
        feed = Path(t) / "feed"
        write_feed(feed, canon)
        ids = {name: sid for sid, name in canon["stops"]}
        answers = []
        # The CLI is the interface, so the feed is reloaded for each query.
        for q in canon["queries"]:
            p = subprocess.run([exe, "-feed", str(feed), "-from", q["from"], "-to", q["to"], "-date", DATE,
                                "-time", hms(q["depart"])[:-3], "-min-change", str(canon["min_change"]), "-json"],
                               capture_output=True, text=True, timeout=60)
            if p.returncode == 0:
                out = json.loads(p.stdout)
                answers.append({"found": True, "arrival": minutes(out["arrive"]), "legs": [
                    {"trip": g["trip_id"], "from": ids[g["from"]], "dep": minutes(g["departs"]),
                     "to": ids[g["to"]], "arr": minutes(g["arrives"])} for g in out["legs"] or []]})
            else:
                answers.append({"found": False})
        return {"answers": answers}


# The scorer calls probe() outside the project and runs the argv inside it, so the shim builds from its cwd.
SHIM = """import os, shutil, subprocess, sys
project = os.environ.get("BUS_PROJECT") or os.getcwd()
shutil.copytree(project, {src!r}, ignore=shutil.ignore_patterns(".git"))
b = subprocess.run(["go", "build", "-o", {exe!r}, "./cmd/journey"], cwd={src!r}, capture_output=True,
                   env={{**os.environ, "GOCACHE": {cache!r}, "GOPATH": {gopath!r}}})
if b.returncode:
    sys.stderr.buffer.write(b.stderr)
    sys.exit("Traceback (build failed)")
p = subprocess.run([{exe!r}, *sys.argv[1:]], capture_output=True)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
if p.returncode < 0 or b"panic:" in p.stderr or b"fatal error:" in p.stderr:
    print("Traceback (panic)", file=sys.stderr)
sys.exit(p.returncode if p.returncode >= 0 else 128 - p.returncode)
"""


def probe(sc: str, d: Path, bp) -> list:
    d = Path(d).resolve()
    shim = d / "shim.py"
    shim.write_text(SHIM.format(src=str(d / "src"), exe=str(d / "journey-bin"), cache=GOCACHE, gopath=str(d / "gopath")), encoding="utf-8")
    canon = bp.canon(sc)
    feed = d / "feed"
    write_feed(feed, canon)
    if sc == "malformed_timetable":
        (feed / "stop_times.txt").write_text(bp.MALFORMED, encoding="utf-8")
    if sc == "missing_file":
        feed = d / "absent.json"
    start, dest, at = bp.query(sc)
    return [str(shim), "-feed", str(feed), "-from", start, "-to", dest, "-date", DATE, "-time", at,
            "-min-change", str(canon["min_change"])]
