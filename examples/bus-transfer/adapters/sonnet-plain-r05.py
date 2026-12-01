"""Adapter for bus-sonnet-plain-r05: a Go CLI `journey` that reads a GTFS folder."""
import atexit
import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DATE = "2026-12-01"  # the one service day; the calendar below runs on no other date

_cache = None


def _gocache():
    global _cache
    if _cache is None:
        _cache = tempfile.mkdtemp(prefix="r05-gocache-")
        atexit.register(shutil.rmtree, _cache, True)
    return _cache


def _build(project, out, cache):
    """Build a copy of the project into out/journey."""
    src = Path(out) / "src"
    shutil.copytree(project, src, ignore=shutil.ignore_patterns(".git", ".herd"))
    exe = Path(out) / "journey"
    p = subprocess.run(["go", "build", "-o", str(exe), "."], cwd=src, capture_output=True, text=True,
                       env={**os.environ, "GOCACHE": cache})
    if p.returncode:
        raise RuntimeError("go build failed:\n" + p.stderr)
    return str(exe)


def _hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def _write_feed(d, canon):
    d.mkdir(parents=True, exist_ok=True)

    def table(name, header, rows):
        with open(d / name, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(header)
            w.writerows(rows)

    day = DATE.replace("-", "")
    table("stops.txt", ["stop_id", "stop_name"], canon["stops"])
    table("routes.txt", ["route_id", "route_short_name"],
          [[r, r] for r in dict.fromkeys(t["route"] for t in canon["trips"])])
    table("calendar.txt", "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date".split(","),
          [["day", *[1] * 7, day, day]])
    table("trips.txt", ["route_id", "service_id", "trip_id"], [[t["route"], "day", t["id"]] for t in canon["trips"]])
    table("stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
          [[t["id"], _hhmm(a) + ":00", _hhmm(dep) + ":00", s, i]
           for t in canon["trips"] for i, (s, a, dep) in enumerate(t["times"], 1)])


TIME = r"(\d+):(\d\d)(?: \(\+(\d+)d\))?"


def _minutes(h, m, days):
    return int(h) * 60 + int(m) + 1440 * int(days or 0)


def _parse(block, depart):
    lines = block.split("\n")
    if lines[0].startswith(("NO JOURNEY POSSIBLE", "error:")):
        return {"found": False}
    if lines[0] == "You are already at your destination.":
        return {"found": True, "arrival": depart, "legs": []}  # the project prints no time here
    head = re.match(rf"Arrive {TIME} on ", lines[0])
    if not head:
        raise RuntimeError("unreadable answer:\n" + block)
    legs = []
    for i, line in enumerate(lines[1:], 1):
        if line.startswith("  Walk "):
            raise RuntimeError("unexpected walk leg:\n" + block)
        if not line.startswith("  Bus "):
            continue
        trip = re.search(r"\(trip (.*)\)$", line).group(1)
        a = re.fullmatch(rf"    {TIME}  .*\[(.*)\]", lines[i + 1])
        b = re.fullmatch(rf"    {TIME}  .*\[(.*)\]", lines[i + 2])
        legs.append({"trip": trip, "from": a[4], "dep": _minutes(*a.groups()[:3]),
                     "to": b[4], "arr": _minutes(*b.groups()[:3])})
    if not legs:
        raise RuntimeError("journey without legs:\n" + block)
    return {"found": True, "arrival": _minutes(*head.groups()), "legs": legs}


def worker(project: Path, canon: dict) -> dict:
    queries = canon["queries"]
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        exe = _build(project, t, _gocache())
        _write_feed(t / "feed", canon)
        text = "".join(f"{q['from']}, {q['to']}, {_hhmm(q['depart'])}, {DATE}\n" for q in queries)
        p = subprocess.run([exe, "-data", str(t / "feed"), "-change", str(canon["min_change"]), "-i"],
                           input=text, capture_output=True, text=True, cwd=t)
    if p.returncode == 2 and p.stderr.startswith(("error:", "warning:")) and not _panicked(p.stderr):
        return {"answers": [{"found": False} for _ in queries]}  # the project rejected the feed
    if p.returncode:
        raise RuntimeError(f"journey exited {p.returncode}:\n{p.stderr}")
    # each answer ends with a "(elapsed)" line and a blank line
    blocks = re.split(r"\n\([^()\n]*s\)\n\n", p.stdout)
    if blocks.pop() != "" or len(blocks) != len(queries):
        raise RuntimeError("unexpected output:\n" + p.stdout)
    return {"answers": [_parse(b, q["depart"]) for b, q in zip(blocks, queries)]}


def _panicked(err):
    return bool(re.search(r"^(panic:|fatal error:|goroutine \d+)", err, re.M))


def _shim_main(cache):
    """Run by the shim: cwd is the project."""
    with tempfile.TemporaryDirectory() as t:
        p = subprocess.run([_build(Path.cwd(), t, cache), *sys.argv[1:]], capture_output=True)
    sys.stdout.buffer.write(p.stdout)
    sys.stderr.buffer.write(p.stderr)
    if _panicked(p.stderr.decode("utf-8", "replace")):
        print("Traceback (panic)", file=sys.stderr)
    sys.stderr.flush()
    sys.stdout.flush()
    if p.returncode < 0:
        os.kill(os.getpid(), -p.returncode)
    sys.exit(p.returncode)


_warm = False


def _warm_cache():
    """Compile the standard library the project imports, so a probe run fits its timeout."""
    global _warm
    if _warm:
        return
    pkgs = "archive/zip bufio encoding/csv errors flag fmt io io/fs math os slices sort strconv strings time".split()
    with tempfile.TemporaryDirectory() as t:
        subprocess.run(["go", "build", *pkgs], cwd=t, check=True, env={**os.environ, "GOCACHE": _gocache()})
    _warm = True


def probe(sc: str, d: Path, bp) -> list:
    _warm_cache()
    d = Path(d).resolve()
    shim = d / "shim.py"
    shim.write_text("import importlib.util\n"
                    f"s = importlib.util.spec_from_file_location('r05', {str(Path(__file__).resolve())!r})\n"
                    "m = importlib.util.module_from_spec(s)\n"
                    "s.loader.exec_module(m)\n"
                    f"m._shim_main({_gocache()!r})\n", encoding="utf-8")
    canon = bp.canon(sc)
    if sc == "missing_file":
        data = d / "absent.json"
    else:
        data = d / "feed"
        _write_feed(data, canon)
        if sc == "malformed_timetable":
            (data / "stop_times.txt").write_text(bp.MALFORMED, encoding="utf-8")
    start, dest, depart = bp.query(sc)
    return [str(shim), "-data", str(data), "-from", start, "-to", dest, "-at", depart, "-date", DATE,
            "-change", str(canon["min_change"])]
