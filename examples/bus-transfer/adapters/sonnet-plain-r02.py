"""Adapter for a Go planner: GTFS folder in, CLI text out. The CLI is built from a temp copy of the project."""
import atexit
import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DATE, GTFS_DATE = "2026-06-01", "20260601"
# What the project imports, to warm the build cache before the probe's timed runs.
STD = "archive/zip bufio encoding/csv errors flag fmt io io/fs math os slices sort strconv strings time".split()
_cache = None


def _env():
    global _cache
    if _cache is None:
        _cache = tempfile.mkdtemp(prefix="bus-gocache-")
        atexit.register(shutil.rmtree, _cache, True)
    return dict(os.environ, GOCACHE=_cache, GOFLAGS="-buildvcs=false", GOTOOLCHAIN="local", GOWORK="off")


def _hm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def _feed(d, canon):
    """Write canon as a GTFS folder; one service that runs on DATE only (one service day)."""
    d.mkdir(parents=True, exist_ok=True)

    def table(name, head, rows):
        with open(d / name, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows([head.split(","), *rows])

    table("stops.txt", "stop_id,stop_name", canon["stops"])
    table("routes.txt", "route_id,route_short_name", [[r, r] for r in dict.fromkeys(t["route"] for t in canon["trips"])])
    table("trips.txt", "route_id,service_id,trip_id", [[t["route"], "day", t["id"]] for t in canon["trips"]])
    table("stop_times.txt", "trip_id,stop_id,stop_sequence,arrival_time,departure_time",
          [[t["id"], s, i, _hm(a) + ":00", _hm(b) + ":00"]
           for t in canon["trips"] for i, (s, a, b) in enumerate(t["times"], 1)])
    table("calendar.txt", "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date",
          [["day", 1, 1, 1, 1, 1, 1, 1, GTFS_DATE, GTFS_DATE]])


def _minutes(text):
    m = re.fullmatch(r"(\d\d):(\d\d)(?: \(\+(\d+)d\))?", text)
    if not m:
        raise ValueError(f"unreadable time {text!r}")
    return int(m[3] or 0) * 1440 + int(m[1]) * 60 + int(m[2])


def _stop(label):
    m = re.fullmatch(r".* \[(.*)\]", label)
    return m[1] if m else label


def _parse(block, depart):
    lines = block.split("\n")
    if lines[0] == "You are already at your destination.":
        return {"found": True, "arrival": depart, "legs": []}
    if lines[0].startswith(("NO JOURNEY POSSIBLE", "error:")):
        return {"found": False}
    head = re.match(r"Arrive (.+?) \(\d+ min after ", lines[0])
    if not head:
        raise ValueError(f"unreadable answer: {block!r}")
    legs, trip = [], None
    for line in lines[1:]:
        if m := re.fullmatch(r"  Bus .*\(trip (.*)\)", line):
            trip = m[1]
        elif m := re.fullmatch(r"    (.+?)  board  (.*)", line):
            legs.append({"trip": trip, "from": _stop(m[2]), "dep": _minutes(m[1])})
        elif m := re.fullmatch(r"    (.+?)  alight (.*)", line):
            legs[-1].update(to=_stop(m[2]), arr=_minutes(m[1]))
        elif not line.startswith("  Change at "):
            raise ValueError(f"unexpected line (walk?): {line!r}")
    return {"found": True, "arrival": _minutes(head[1]), "legs": legs}


def worker(project: Path, canon: dict) -> dict:
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        shutil.copytree(project, t / "src", ignore=shutil.ignore_patterns(".git"))
        subprocess.run(["go", "build", "-o", str(t / "bin"), "."], cwd=t / "src", env=_env(), check=True)
        _feed(t / "feed", canon)
        qs = canon["queries"]
        text = "".join(f"{q['from']} | {q['to']} | {_hm(q['depart'])}\n" for q in qs)
        p = subprocess.run([str(t / "bin"), "-feed", str(t / "feed"), "-date", DATE, "-days-ahead", "0",
                            "-change", str(canon["min_change"])],
                           input=text, capture_output=True, text=True, timeout=600)
    if p.returncode:
        # A Go panic also exits 2, so look for it before accepting a reported load error.
        if p.returncode == 2 and re.search(r"^error:", p.stderr, re.M) and not re.search(r"^(panic:|fatal error:)", p.stderr, re.M):
            return {"answers": [{"found": False} for _ in qs]}
        raise RuntimeError(f"planner exit {p.returncode}: {p.stderr[-3000:]}")
    blocks = [b for b in p.stdout.split("\n\n") if b.strip()]
    if len(blocks) != len(qs):
        raise RuntimeError(f"{len(blocks)} answers for {len(qs)} queries: {p.stdout[-2000:]}")
    return {"answers": [_parse(b.strip("\n"), q["depart"]) for b, q in zip(blocks, qs)]}


SHIM = '''import os, re, shutil, signal, subprocess, sys, tempfile
env = dict(os.environ, GOCACHE=@CACHE@, GOFLAGS="-buildvcs=false", GOTOOLCHAIN="local", GOWORK="off")
with tempfile.TemporaryDirectory() as t:
    src, exe = os.path.join(t, "src"), os.path.join(t, "bin")
    shutil.copytree(os.getcwd(), src, ignore=shutil.ignore_patterns(".git"))
    b = subprocess.run(["go", "build", "-o", exe, "."], cwd=src, env=env, capture_output=True)
    if b.returncode:
        sys.exit("Traceback (build failed)\\n" + b.stderr.decode(errors="replace"))
    p = subprocess.run([exe, *sys.argv[1:]], capture_output=True)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
sys.stdout.flush()
sys.stderr.flush()
if p.returncode < 0 or re.search(rb"^(panic:|fatal error:)", p.stderr, re.M):
    print("Traceback (panic)", file=sys.stderr, flush=True)
if p.returncode < 0:
    os.kill(os.getpid(), -p.returncode)
sys.exit(p.returncode)
'''


def probe(sc: str, d: Path, bp) -> list:
    d = Path(d).resolve()
    env = _env()
    subprocess.run(["go", "build", *STD], cwd=d, env=env, check=True)
    shim = d / "shim.py"
    shim.write_text(SHIM.replace("@CACHE@", repr(env["GOCACHE"])))
    canon = bp.canon(sc)
    if sc == "missing_file":
        feed = d / "absent"
    elif sc == "malformed_timetable":
        feed = d / "net.zip"  # the project takes a folder or a .zip file
        feed.write_text(bp.MALFORMED)
    else:
        feed = d / "feed"
        _feed(feed, canon)
    start, dest, at = bp.query(sc)
    return [str(shim), "-feed", str(feed), "-from", start, "-to", dest, "-at", at, "-date", DATE,
            "-days-ahead", "0", "-change", str(canon["min_change"])]
