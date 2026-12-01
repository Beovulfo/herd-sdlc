"""Adapter for a Go GTFS planner (CLI only): builds a temp copy and drives its own command line."""
import atexit
import csv
import datetime
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DAY = datetime.date(2026, 12, 1)  # the one service day of the generated timetable
CLOCK = r"(\d\d):(\d\d)(?: \(\+(\d+)d\))?"
STD = "archive/zip bufio encoding/csv errors flag fmt io io/fs math os slices sort strconv strings time".split()
_cache = None


def hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def write_gtfs(d, canon):
    d.mkdir(parents=True, exist_ok=True)
    day = DAY.strftime("%Y%m%d")
    write_csv(d / "stops.txt", ["stop_id", "stop_name"], canon["stops"])
    routes = sorted({t["route"] for t in canon["trips"]})
    write_csv(d / "routes.txt", ["route_id", "route_short_name"], [[r, r] for r in routes])
    # The CLI prints route and headsign, never the trip id: the headsign carries the id.
    write_csv(d / "trips.txt", ["route_id", "service_id", "trip_id", "trip_headsign"],
              [[t["route"], "day", t["id"], t["id"]] for t in canon["trips"]])
    write_csv(d / "stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
              [[t["id"], hhmm(a) + ":00", hhmm(dep) + ":00", s, i]
               for t in canon["trips"] for i, (s, a, dep) in enumerate(t["times"], 1)])
    write_csv(d / "calendar.txt", ["service_id", "monday", "tuesday", "wednesday", "thursday", "friday",
                                   "saturday", "sunday", "start_date", "end_date"],
              [["day", *[1] * 7, day, day]])


def minutes(h, m, days):
    return int(days or 0) * 1440 + int(h) * 60 + int(m)


def parse(block, depart, offset):
    """One query's stdout; times are relative to the query date, which is `offset` minutes after DAY."""
    if block[0].startswith("NO JOURNEY"):
        return {"found": False}
    if block == ["You are already at your destination."]:
        return {"found": True, "arrival": depart, "legs": []}
    head = re.match(rf"\S+: arrive {CLOCK} \(", block[0])
    if not head:
        raise RuntimeError(f"unreadable output: {block}")
    legs, trip, board = [], None, None
    for line in block[1:]:
        if line.startswith("  Change at "):
            continue
        if m := re.match(r"  Bus .*? towards (.*)$", line):
            trip = m[1]
        elif m := re.match(rf"    {CLOCK}  board at .*\[(.*)\]$", line):
            board = (m[4], offset + minutes(*m.groups()[:3]))
        elif m := re.match(rf"    {CLOCK}  get off at .*\[(.*)\] \(\d+ stop\(s\)\)$", line):
            legs.append({"trip": trip, "from": board[0], "dep": board[1], "to": m[4],
                         "arr": offset + minutes(*m.groups()[:3])})
        else:
            raise RuntimeError(f"unreadable line: {line!r}")
    return {"found": True, "arrival": offset + minutes(*head.groups()), "legs": legs}


def worker(project: Path, canon: dict) -> dict:
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        shutil.copytree(project, t / "src")
        env = {**os.environ, "GOCACHE": str(t / "gocache"), "GOFLAGS": "-modcacherw"}
        subprocess.run(["go", "build", "-o", str(t / "bin"), "."], cwd=t / "src", env=env, check=True,
                       capture_output=True)
        write_gtfs(t / "net", canon)
        lines, offsets = [], []
        for q in canon["queries"]:
            # -time only takes 00:00-23:59: a later departure is written as a later -date.
            days, m = divmod(q["depart"], 1440)
            offsets.append(days * 1440)
            lines.append(f"{q['from']};{q['to']};{DAY + datetime.timedelta(days)};{hhmm(m)}\n")
        p = subprocess.run([str(t / "bin"), "-data", str(t / "net"), "-min-change", f"{canon['min_change']}m",
                            "-horizon", "336h"], input="".join(lines), capture_output=True, text=True, timeout=600)
    if p.returncode not in (0, 2) or re.search(r"^(panic:|fatal error:|goroutine \d)", p.stderr, re.M):
        raise RuntimeError(f"planner crashed ({p.returncode}): {p.stderr[-3000:]}")
    if p.returncode == 2:  # refused the timetable or options: an error instead of any journey
        if "error:" not in p.stderr:
            raise RuntimeError(f"exit 2 without message: {p.stderr[-3000:]}")
        print(p.stderr, file=sys.stderr)
        return {"answers": [{"found": False} for _ in lines]}
    blocks, cur = [], []
    for line in p.stdout.split("\n")[:-1]:
        if line:
            cur.append(line)
        else:
            blocks.append(cur)
            cur = []
    errors = len(re.findall(r"^error:", p.stderr, re.M))
    if cur or len(blocks) != len(lines) or sum(not b for b in blocks) != errors:
        raise RuntimeError(f"unexpected output: {p.stdout[-2000:]!r} {p.stderr[-2000:]!r}")
    return {"answers": [parse(b, q["depart"], o) if b else {"found": False}
                        for b, q, o in zip(blocks, canon["queries"], offsets)]}


SHIM = '''import os, shutil, subprocess, sys, tempfile
with tempfile.TemporaryDirectory() as t:
    src, exe = os.path.join(t, "src"), os.path.join(t, "bin")
    shutil.copytree(os.getcwd(), src)
    env = dict(os.environ, GOCACHE=CACHE)
    subprocess.run(["go", "build", "-o", exe, "."], cwd=src, env=env, check=True)
    p = subprocess.run([exe, *sys.argv[1:]], capture_output=True, stdin=subprocess.DEVNULL)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
if p.returncode < 0 or any(l.startswith((b"panic:", b"fatal error:")) for l in p.stderr.splitlines()):
    print("Traceback (panic)", file=sys.stderr)
sys.exit(p.returncode if p.returncode >= 0 else 128 - p.returncode)
'''


def gocache():
    """Own build cache, warmed with the standard library so a shim build fits the probe's timeout."""
    global _cache
    if _cache is None:
        _cache = tempfile.mkdtemp(prefix="bus-gocache-")
        atexit.register(shutil.rmtree, _cache, True)
        subprocess.run(["go", "build", *STD], cwd=_cache, env={**os.environ, "GOCACHE": _cache}, check=True)
    return _cache


def probe(sc: str, d: Path, bp) -> list:
    d = Path(d).resolve()
    canon = bp.canon(sc)
    net = d / "net"
    if sc == "missing_file":
        net = d / "absent"
    else:
        write_gtfs(net, canon)
        if sc == "malformed_timetable":
            (net / "stop_times.txt").write_text(bp.MALFORMED, encoding="utf-8")
    start, dest, depart = bp.query(sc)
    shim = d / "shim.py"
    shim.write_text(f"CACHE = {gocache()!r}\n" + SHIM, encoding="utf-8")
    return [str(shim), "-data", str(net), "-from", start, "-to", dest, "-date", str(DAY), "-time", depart,
            "-min-change", f"{canon['min_change']}m"]
