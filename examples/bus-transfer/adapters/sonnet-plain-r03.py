"""Adapter for bus-sonnet-plain-r03: a Go CLI reading a GTFS directory. See ADAPTER_SPEC.md."""
import csv
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

DATE = "2026-01-05"  # the one service day; no trip runs on the days around it
# own build cache, shared between runs so that a probe build fits the probe's timeout
GOCACHE = os.path.join(tempfile.gettempdir(), "adapter-bus-sonnet-plain-r03-gocache")


def go(args, cwd):
    env = dict(os.environ, GOCACHE=GOCACHE, GOTOOLCHAIN="local", GOWORK="off", GOFLAGS="")
    p = subprocess.run(["go", *args], cwd=cwd, env=env, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError("go " + " ".join(args) + " failed:\n" + p.stdout + p.stderr)


def build(project, tmp):
    src, exe = Path(tmp) / "src", Path(tmp) / "busplanner"
    shutil.copytree(project, src, ignore=shutil.ignore_patterns(".git"))
    go(["build", "-o", str(exe), "."], src)
    return str(exe)


def hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def minutes(h, m, days):
    return int(days or 0) * 1440 + int(h) * 60 + int(m)


def write_feed(d, canon):
    """Writes canon as GTFS. The headsign is a token naming the trip: the CLI prints it, but no trip id."""
    d.mkdir(exist_ok=True)

    def table(name, head, rows):
        with open(d / name, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(head)
            w.writerows(rows)

    trips = canon["trips"]
    table("stops.txt", ["stop_id", "stop_name"], canon["stops"])
    table("routes.txt", ["route_id", "route_short_name"], [[r, r] for r in dict.fromkeys(t["route"] for t in trips)])
    table("trips.txt", ["route_id", "service_id", "trip_id", "trip_headsign"],
          [[t["route"], "day", t["id"], f"T{i}"] for i, t in enumerate(trips)])
    table("stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
          [[t["id"], hhmm(a), hhmm(dep), s, n] for t in trips for n, (s, a, dep) in enumerate(t["times"], 1)])
    table("calendar_dates.txt", ["service_id", "date", "exception_type"],
          [["day", DATE.replace("-", ""), 1]] if trips else [])


TIME = r"(\d+):(\d\d)(?: \(\+(\d+) day\))?"
STOP = r".*\[([^\[\]]*)\]"


def parse(block, depart, trip_ids):
    head = block[0]
    if head.startswith(("NO JOURNEY ", "error:")):
        return {"found": False}
    if head == "You are already at your destination.":
        return {"found": True, "arrival": depart, "legs": []}  # the CLI prints no time here
    m = re.fullmatch(rf"Arrive {TIME} \(\d+ changes?\)", head)
    if not m:
        raise RuntimeError(f"unreadable answer: {block}")
    arrival, legs, leg = minutes(*m.groups()), [], None
    for line in block[1:]:
        if b := re.fullmatch(rf"  {TIME}  board bus .* towards T(\d+) at {STOP}", line):
            h, mi, days, token, stop = b.groups()
            leg = {"trip": trip_ids[int(token)], "from": stop, "dep": minutes(h, mi, days)}
        elif (a := re.fullmatch(rf"  {TIME}  get off at {STOP}", line)) and leg:
            h, mi, days, stop = a.groups()
            legs.append(dict(leg, to=stop, arr=minutes(h, mi, days)))
            leg = None
        elif not line.startswith("  change at "):
            raise RuntimeError(f"unreadable line: {line!r}")
    if leg or not legs:
        raise RuntimeError(f"incomplete journey: {block}")
    return {"found": True, "arrival": arrival, "legs": legs}


def worker(project: Path, canon: dict) -> dict:
    queries = canon["queries"]
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(project, tmp)
        data = Path(tmp) / "feed"
        write_feed(data, canon)
        asked = "".join(f"{q['from']};{q['to']};{hhmm(q['depart'])}\n" for q in queries)
        # one load, all questions on stdin; stderr is merged so that an error keeps its place among the answers
        p = subprocess.run([exe, "-data", str(data), "-date", DATE, "-min-change", str(canon["min_change"])],
                           input=asked, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=600)
    out = p.stdout
    if p.returncode < 0 or re.search(r"^(panic:|fatal error:|goroutine \d+)", out, re.M):
        raise RuntimeError(f"project crashed ({p.returncode}):\n{out[-4000:]}")
    ready = "enter one question per line as: from;to;HH:MM\n"
    if ready not in out:
        if p.returncode == 2 and re.search(r"^error:", out, re.M):  # refused the network
            return {"answers": [{"found": False} for _ in queries]}
        raise RuntimeError(f"project failed ({p.returncode}):\n{out[-4000:]}")
    if p.returncode:
        raise RuntimeError(f"project failed ({p.returncode}):\n{out[-4000:]}")
    blocks = []
    for line in out.split(ready, 1)[1].splitlines():
        if line.startswith("  ") and blocks:
            blocks[-1].append(line)
        else:
            blocks.append([line])
    if len(blocks) != len(queries):
        raise RuntimeError(f"{len(blocks)} answers for {len(queries)} queries:\n{out[-4000:]}")
    ids = [t["id"] for t in canon["trips"]]
    return {"answers": [parse(b, q["depart"], ids) for b, q in zip(blocks, queries)]}


def cli():
    """The probe shim's body: build the project in the current directory, run it with the same arguments."""
    with tempfile.TemporaryDirectory() as tmp:
        p = subprocess.run([build(os.getcwd(), tmp), *sys.argv[1:]], capture_output=True)
    sys.stdout.buffer.write(p.stdout)
    sys.stderr.buffer.write(p.stderr)
    if p.returncode < 0 or re.search(rb"^(panic:|fatal error:)", p.stderr, re.M):
        print("Traceback (panic)", file=sys.stderr)
    sys.stdout.flush()
    sys.stderr.flush()
    if p.returncode < 0:
        signal.signal(-p.returncode, signal.SIG_DFL)
        os.kill(os.getpid(), -p.returncode)
    sys.exit(p.returncode)


def probe(sc: str, d: Path, bp) -> list:
    d = Path(d).resolve()
    # warm the cache here, where no timeout applies
    go(["build", "archive/zip", "bufio", "encoding/csv", "flag", "fmt", "slices", "sort", "time"], d)
    data = d / ("absent" if sc == "missing_file" else "feed")
    if sc != "missing_file":
        write_feed(data, bp.canon(sc))
        if sc == "malformed_timetable":
            (data / "stop_times.txt").write_text(bp.MALFORMED, encoding="utf-8")
    start, dest, depart = bp.query(sc)
    shim = d / "shim.py"
    shim.write_text("import importlib.util\n"
                    f"s = importlib.util.spec_from_file_location('adapter', {str(Path(__file__).resolve())!r})\n"
                    "m = importlib.util.module_from_spec(s)\n"
                    "s.loader.exec_module(m)\n"
                    "m.cli()\n", encoding="utf-8")
    return [str(shim), "-data", str(data), "-date", DATE, "-min-change", str(bp.canon(sc)["min_change"]),
            "-from", start, "-to", dest, "-at", depart]
