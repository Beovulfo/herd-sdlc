"""Adapter for bus-sonnet-plain-r10 (Go CLI, GTFS input)."""
import csv
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DATE = "2026-12-01"
GOCACHE = os.path.join(tempfile.gettempdir(), "bus-sonnet-plain-r10-gocache")
PANIC = re.compile(r"^(panic|fatal error):", re.M)


def go_build(src, out):
    env = dict(os.environ, GOCACHE=GOCACHE, GOTOOLCHAIN="local", GOWORK="off")
    p = subprocess.run(["go", "build", "-o", str(out), "."], cwd=src, env=env, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError("go build failed:\n" + p.stderr)


def build(project, tmp):
    src = Path(tmp) / "src"
    shutil.copytree(project, src, ignore=shutil.ignore_patterns(".git", "journey"))
    go_build(src, Path(tmp) / "bin")
    return str(Path(tmp) / "bin")


def hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def minutes(h, m, s, d):
    if s and int(s):
        raise ValueError("non-whole minute in output")
    return int(d or 0) * 1440 + int(h) * 60 + int(m)


T = r"(\d+):(\d\d)(?::(\d\d))?(?: \(\+(\d+)d\))?"


def write_feed(d, canon):
    d.mkdir()

    def table(name, head, rows):
        with open(d / name, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(head)
            w.writerows(rows)

    table("stops.txt", ["stop_id", "stop_name"], canon["stops"])
    table("routes.txt", ["route_id"], [[r] for r in dict.fromkeys(t["route"] for t in canon["trips"])])
    # one service day only
    day = DATE.replace("-", "")
    table("calendar.txt", ["service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
                           "sunday", "start_date", "end_date"], [["s", *[1] * 7, day, day]])
    table("trips.txt", ["route_id", "service_id", "trip_id"], [[t["route"], "s", t["id"]] for t in canon["trips"]])
    table("stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
          [[t["id"], hhmm(a) + ":00", hhmm(dep) + ":00", s, i]
           for t in canon["trips"] for i, (s, a, dep) in enumerate(t["times"], 1)])


def parse(block, depart):
    first = block[0]
    if first.startswith(("NO JOURNEY POSSIBLE", "ERROR:")):
        return {"found": False}
    if first == "You are already at your destination.":
        return {"found": True, "arrival": depart, "legs": []}
    arrival = minutes(*re.match(f"Arrive {T} ", first).groups())
    legs, trip = [], None
    for line in block[1:]:
        if line.startswith("  walk "):
            raise ValueError("unexpected walk leg: " + line)
        if line.startswith("  bus "):
            trip = re.search(r"\(trip (.*?)\)(?:  \(frequency.*)?$", line).group(1)
            continue
        m = re.match(f"      {T}  (board at|get off at) (.*)$", line)
        if not m:
            continue
        when, kind, name = minutes(*m.groups()[:4]), m.group(5), m.group(6).strip()
        br = re.search(r"\[([^\[\]]*)\]$", name)
        stop = br.group(1) if br else name
        if kind == "board at":
            legs.append({"trip": trip, "from": stop, "dep": when})
        else:
            legs[-1].update(to=stop, arr=when)
    return {"found": True, "arrival": arrival, "legs": legs}


def worker(project: Path, canon: dict) -> dict:
    qs = canon["queries"]
    with tempfile.TemporaryDirectory() as t:
        exe = build(project, t)
        feed = Path(t) / "feed"
        write_feed(feed, canon)
        buf = io.StringIO()
        csv.writer(buf, lineterminator="\n").writerows([q["from"], q["to"], hhmm(q["depart"])] for q in qs)
        p = subprocess.run([exe, "-gtfs", str(feed), "-change", str(canon["min_change"]), "-days", "1",
                            "-date", DATE], input=buf.getvalue(), capture_output=True, text=True, cwd=t)
    if PANIC.search(p.stderr) or p.returncode not in (0, 1):
        raise RuntimeError(f"project crashed ({p.returncode}):\n{p.stderr[-3000:]}")
    if p.returncode == 1:
        if "ERROR:" not in p.stderr:
            raise RuntimeError(p.stderr[-3000:])
        if not p.stdout:  # load error: no journeys at all
            return {"answers": [{"found": False} for _ in qs]}
        raise RuntimeError(p.stderr[-3000:])
    blocks = [b.split("\n") for b in p.stdout.split("\n\n") if b.strip()]
    if len(blocks) != len(qs):
        raise RuntimeError(f"{len(blocks)} answers for {len(qs)} queries:\n{p.stdout[-3000:]}")
    return {"answers": [parse(b, q["depart"]) for b, q in zip(blocks, qs)]}


def warm_cache():
    """Compile the standard library into GOCACHE so the shim's build fits the probe timeout."""
    with tempfile.TemporaryDirectory() as t:
        pkgs = ["archive/zip", "bufio", "encoding/csv", "errors", "flag", "fmt", "io", "io/fs", "os", "slices",
                "sort", "strconv", "strings", "time"]
        (Path(t) / "go.mod").write_text("module warm\n\ngo 1.21\n")
        (Path(t) / "main.go").write_text(
            "package main\nimport (\n" + "".join(f'_ "{p}"\n' for p in pkgs) + ")\nfunc main() {}\n")
        go_build(t, Path(t) / "bin")


SHIM = """import importlib.util, os, subprocess, sys, tempfile
from pathlib import Path
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("adapter", {adapter!r})
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as t:
    p = subprocess.run([a.build(Path.cwd(), t), *sys.argv[1:]], capture_output=True)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
if a.PANIC.search(p.stderr.decode("utf-8", "replace")):
    print("Traceback (panic)", file=sys.stderr)
sys.stdout.flush()
sys.stderr.flush()
if p.returncode < 0:
    os.kill(os.getpid(), -p.returncode)
sys.exit(p.returncode)
"""


def probe(sc: str, d: Path, bp) -> list:
    d = Path(d).resolve()
    warm_cache()
    shim = d / "shim.py"
    shim.write_text(SHIM.format(adapter=str(Path(__file__).resolve())))
    canon = bp.canon(sc)
    feed = d / "net"
    if sc == "missing_file":
        feed = d / "absent.json"
    else:
        write_feed(feed, canon)
        if sc == "malformed_timetable":
            (feed / "stop_times.txt").write_text(bp.MALFORMED)
    start, dest, at = bp.query(sc)
    return [str(shim), "-gtfs", str(feed), "-from", start, "-to", dest, "-at", at,
            "-change", str(canon["min_change"]), "-days", "1", "-date", DATE]
