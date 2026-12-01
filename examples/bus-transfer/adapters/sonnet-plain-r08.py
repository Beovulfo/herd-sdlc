"""Adapter for bus-sonnet-plain-r08 (Go CLI `journey`, GTFS input, text output).

The CLI prints no trip id, so each trip's id is written as its trip_headsign and read back from "towards <id>".
The CLI takes only 00:00-23:59, so a departure past midnight is asked on the following date.
Only the one service date is active in calendar.txt, and -days 0: no wrapping to another day's buses.
"""
import csv
import datetime
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

DATE = datetime.date(2026, 12, 1)
GOCACHE = str(Path(tempfile.gettempdir()) / "bus-sonnet-plain-r08-gocache")


def build(project, out):
    """Build the project from a temp copy into directory `out`; return the binary path."""
    src, binary = Path(out) / "src", Path(out) / "journey.bin"
    shutil.copytree(project, src, ignore=shutil.ignore_patterns(".git", ".claude", "journey"))
    p = subprocess.run(["go", "build", "-o", str(binary), "."], cwd=src, capture_output=True, text=True,
                       env=dict(os.environ, GOCACHE=GOCACHE, GOTOOLCHAIN="local", GOFLAGS=""))
    if p.returncode:
        raise RuntimeError("go build failed:\n" + p.stderr)
    return str(binary)


def hms(m):
    return f"{m // 60:02d}:{m % 60:02d}:00"


def table(d, name, head, rows):
    with open(d / name, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(head)
        w.writerows(rows)


def write_feed(d, canon):
    d.mkdir(parents=True, exist_ok=True)
    day = DATE.strftime("%Y%m%d")
    table(d, "stops.txt", ["stop_id", "stop_name"], canon["stops"])
    table(d, "routes.txt", ["route_id", "route_short_name", "route_type"],
          [[r, r, 3] for r in dict.fromkeys(t["route"] for t in canon["trips"])])
    table(d, "calendar.txt", ["service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
                              "sunday", "start_date", "end_date"], [["s", 1, 1, 1, 1, 1, 1, 1, day, day]])
    table(d, "trips.txt", ["route_id", "service_id", "trip_id", "trip_headsign"],
          [[t["route"], "s", t["id"], t["id"]] for t in canon["trips"]])
    table(d, "stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
          [[t["id"], hms(a), hms(dep), s, i] for t in canon["trips"] for i, (s, a, dep) in enumerate(t["times"], 1)])


def minutes(text, day_offset):
    m = re.fullmatch(r"(\d\d):(\d\d)(?: \(\+(\d+)d\))?", text)
    if not m:
        raise ValueError(f"unreadable time {text!r}")
    return (day_offset + int(m[3] or 0)) * 1440 + int(m[1]) * 60 + int(m[2])


def stop_id(text):
    m = re.search(r"\[([^\[\]]*)\]$", text)
    return m[1] if m else text


T = r"(\d\d:\d\d(?::\d\d)?(?: \([+-]\d+d\))?)"


def parse(block, q):
    if block.startswith(("NO JOURNEY", "error:")):
        return {"found": False}
    if block.startswith("You are already at your destination."):
        # no time is printed; the spec fixes arrival = depart
        return {"found": True, "arrival": q["depart"], "legs": []}
    offset = q["depart"] // 1440
    head = re.match(r"\w{3} [\d-]+: arrive " + T + ",", block)
    if not head:
        raise ValueError(f"unreadable answer: {block!r}")
    legs, trip = [], None
    for line in block.splitlines()[1:]:
        if m := re.fullmatch(r"  Bus .* towards (.*)", line):
            trip = m[1]
        elif m := re.fullmatch("    " + T + "  board at (.*)", line):
            legs.append({"trip": trip, "from": stop_id(m[2]), "dep": minutes(m[1], offset)})
        elif m := re.fullmatch("    " + T + r"  get off at (.*) \(\d+ stop\(s\)\)", line):
            legs[-1].update(to=stop_id(m[2]), arr=minutes(m[1], offset))
        elif not line.startswith(("  Change at ", "  Walk from ", "(searched in ")):
            raise ValueError(f"unreadable line: {line!r}")
    return {"found": True, "arrival": minutes(head[1], offset), "legs": legs}


def worker(project: Path, canon: dict) -> dict:
    with tempfile.TemporaryDirectory() as t:
        binary = build(project, t)
        feed = Path(t) / "feed"
        write_feed(feed, canon)
        lines = []
        for q in canon["queries"]:
            k, m = divmod(q["depart"], 1440)
            date = DATE + datetime.timedelta(days=k)
            lines.append(f"{q['from']} ; {q['to']} ; {m // 60:02d}:{m % 60:02d} ; {date}\n")
        p = subprocess.run([binary, "-feed", str(feed), "-change", str(canon["min_change"]), "-days", "0"],
                           input="".join(lines), capture_output=True, text=True, timeout=600)
    if p.returncode:
        # a reported load error is "no journey"; a panic or signal is a real crash
        if p.returncode == 2 and re.search(r"^error:", p.stderr, re.M) and "goroutine " not in p.stderr:
            return {"answers": [{"found": False} for _ in canon["queries"]]}
        raise RuntimeError(f"journey exited {p.returncode}:\n{p.stderr[-3000:]}")
    blocks = [b for b in p.stdout.split("\n\n") if b.strip()]
    if len(blocks) != len(canon["queries"]):
        raise RuntimeError(f"{len(blocks)} answers for {len(canon['queries'])} queries:\n{p.stdout[-3000:]}")
    return {"answers": [parse(b, q) for b, q in zip(blocks, canon["queries"])]}


SHIM = '''import os, shutil, subprocess, sys, tempfile
from pathlib import Path
project = os.getcwd()
with tempfile.TemporaryDirectory() as t:
    shutil.copytree(project, Path(t) / "src", ignore=shutil.ignore_patterns(".git", ".claude", "journey"))
    b = str(Path(t) / "journey.bin")
    p = subprocess.run(["go", "build", "-o", b, "."], cwd=Path(t) / "src", capture_output=True,
                       env=dict(os.environ, GOCACHE=GOCACHE, GOTOOLCHAIN="local", GOFLAGS=""))
    if p.returncode:
        sys.stderr.buffer.write(p.stderr)
        sys.exit("Traceback (build failed)")
    p = subprocess.run([b, *sys.argv[1:]], capture_output=True, stdin=subprocess.DEVNULL, timeout=15)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
if b"goroutine " in p.stderr and (b"panic:" in p.stderr or b"fatal error:" in p.stderr):
    sys.stderr.write("Traceback (panic)\\n")
sys.stdout.flush()
sys.stderr.flush()
if p.returncode < 0:
    os.kill(os.getpid(), -p.returncode)
sys.exit(p.returncode)
'''

_warm = False


def warm():
    """Fill GOCACHE with the stdlib once, so a shim's build fits in the probe's timeout."""
    global _warm
    if _warm:
        return
    pkgs = ["archive/zip", "bufio", "encoding/binary", "encoding/csv", "errors", "flag", "fmt", "io", "io/fs",
            "math", "os", "slices", "sort", "strconv", "strings", "time"]
    subprocess.run(["go", "build", *pkgs], check=True, capture_output=True, cwd=tempfile.gettempdir(),
                   env=dict(os.environ, GOCACHE=GOCACHE, GOTOOLCHAIN="local", GOFLAGS="", GO111MODULE="off"))
    _warm = True


def probe(sc: str, d: Path, bp) -> list:
    warm()
    d = Path(d).resolve()
    shim = d / "shim.py"
    shim.write_text(f"GOCACHE = {GOCACHE!r}\n" + SHIM, encoding="utf-8")
    start, dest, at = bp.query(sc)
    canon = bp.canon(sc)
    feed = d / ("absent.json" if sc == "missing_file" else "feed")
    if sc != "missing_file":
        write_feed(feed, canon)
        if sc == "malformed_timetable":
            (feed / "stop_times.txt").write_text(bp.MALFORMED, encoding="utf-8")
    return [str(shim), "-feed", str(feed), "-from", start, "-to", dest, "-time", at, "-date", str(DATE),
            "-change", str(canon["min_change"]), "-days", "0"]
